from datetime import timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Case, Count, F, IntegerField, Q, Value, When
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from .forms import ApplicationUpdateForm, SignUpForm, UserProfileForm
from .models import Application, Bookmark, Category, Opportunity, UserProfile


def active_opportunities():
    return (
        Opportunity.objects.filter(status=Opportunity.Status.PUBLISHED)
        .filter(Q(deadline__isnull=True) | Q(deadline__gt=timezone.now()))
        .select_related("category")
    )


def _user_opportunity_state(user):
    if not user.is_authenticated:
        return set(), {}
    bookmarked_ids = set(
        Bookmark.objects.filter(user=user).values_list("opportunity_id", flat=True)
    )
    tracked_applications = {
        app["opportunity_id"]: app["status"]
        for app in Application.objects.filter(user=user).values("opportunity_id", "status")
    }
    return bookmarked_ids, tracked_applications


def _safe_redirect_target(request, fallback_url):
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER")
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return fallback_url


def _recommended_opportunities_for_profile(profile, user, limit=4):
    if not profile.has_meaningful_progress():
        return Opportunity.objects.none()

    queryset = active_opportunities().exclude(
        id__in=Application.objects.filter(user=user).values_list("opportunity_id", flat=True)
    )
    preferred_category_ids = list(profile.preferred_categories.values_list("id", flat=True))
    terms = []
    for raw in (profile.fields_of_interest, profile.skills):
        for token in raw.split(","):
            cleaned = token.strip()
            if len(cleaned) >= 2 and cleaned.lower() not in terms:
                terms.append(cleaned.lower())
            if len(terms) >= 8:
                break
        if len(terms) >= 8:
            break

    match_filter = Q()
    score_cases = []
    if preferred_category_ids:
        match_filter |= Q(category_id__in=preferred_category_ids)
        score_cases.append(When(category_id__in=preferred_category_ids, then=Value(4)))

    for term in terms:
        term_q = (
            Q(title__icontains=term)
            | Q(summary__icontains=term)
            | Q(description__icontains=term)
            | Q(category__name__icontains=term)
        )
        match_filter |= term_q
        score_cases.append(When(term_q, then=Value(2)))

    if profile.preferred_work_mode == UserProfile.WorkPreference.REMOTE:
        remote_q = Q(is_remote=True) | Q(work_mode=Opportunity.WorkMode.REMOTE)
        match_filter |= remote_q
        score_cases.append(When(remote_q, then=Value(1)))
    elif profile.preferred_work_mode in {
        UserProfile.WorkPreference.HYBRID,
        UserProfile.WorkPreference.ONSITE,
    }:
        mode_q = Q(work_mode=profile.preferred_work_mode)
        match_filter |= mode_q
        score_cases.append(When(mode_q, then=Value(1)))

    if profile.preferred_location.strip():
        loc_q = Q(location__icontains=profile.preferred_location.strip()) | Q(
            country__icontains=profile.preferred_location.strip()
        )
        match_filter |= loc_q
        score_cases.append(When(loc_q, then=Value(2)))
    elif profile.country.strip():
        country_q = Q(country__icontains=profile.country.strip()) | Q(
            location__icontains=profile.country.strip()
        )
        match_filter |= country_q
        score_cases.append(When(country_q, then=Value(1)))

    if not match_filter:
        return Opportunity.objects.none()

    if not score_cases:
        return queryset.filter(match_filter)[:limit]

    # Sum matching criteria using distinct conditional scores where supported.
    score_expr = Value(0, output_field=IntegerField())
    for when_clause in score_cases:
        score_expr = score_expr + Case(when_clause, default=Value(0), output_field=IntegerField())

    return (
        queryset.filter(match_filter)
        .annotate(match_score=score_expr)
        .order_by("-match_score", "-is_featured", "-published_at", "-created_at")[:limit]
    )


def signup(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        UserProfile.objects.get_or_create(user=user)
        login(request, user)
        messages.success(request, "Welcome to JobSiker. Your career workspace is ready.")
        return redirect("dashboard")
    return render(request, "registration/signup.html", {"form": form})


def home(request):
    now = timezone.now()
    opportunities = active_opportunities()
    categories = list(
        Category.objects.filter(is_active=True).annotate(
            open_count=Count(
                "opportunities",
                filter=Q(opportunities__status=Opportunity.Status.PUBLISHED)
                & (Q(opportunities__deadline__isnull=True) | Q(opportunities__deadline__gt=now)),
            )
        )
    )
    country_choices = list(
        opportunities.exclude(country="")
        .values_list("country", flat=True)
        .distinct()
        .order_by("country")
    )
    bookmarked_ids, tracked_applications = _user_opportunity_state(request.user)
    return render(
        request,
        "opportunities/home.html",
        {
            "featured_opportunities": opportunities.filter(is_featured=True)[:3],
            "latest_opportunities": opportunities[:6],
            "categories": categories,
            "opportunity_count": opportunities.count(),
            "category_count": len(categories),
            "country_choices": country_choices,
            "bookmarked_ids": bookmarked_ids,
            "tracked_applications": tracked_applications,
        },
    )


def opportunity_list(request):
    now = timezone.now()
    base_queryset = active_opportunities()
    queryset = base_queryset

    query = request.GET.get("q", "").strip()
    kind = request.GET.get("type", "").strip()
    country = request.GET.get("country", "").strip()
    location = request.GET.get("location", "").strip()
    mode = request.GET.get("mode", "").strip()
    paid = request.GET.get("paid", "").strip()
    deadline = request.GET.get("deadline", "").strip()
    category = request.GET.get("category", "").strip()
    sort = request.GET.get("sort", "featured").strip() or "featured"

    if query:
        queryset = queryset.filter(
            Q(title__icontains=query)
            | Q(organisation__icontains=query)
            | Q(summary__icontains=query)
            | Q(description__icontains=query)
            | Q(location__icontains=query)
            | Q(country__icontains=query)
            | Q(category__name__icontains=query)
            | Q(source_name__icontains=query)
        )
    if kind in Opportunity.Kind.values:
        queryset = queryset.filter(kind=kind)
    else:
        kind = ""

    if country:
        if country.lower() == "remote":
            queryset = queryset.filter(Q(is_remote=True) | Q(work_mode=Opportunity.WorkMode.REMOTE))
        else:
            queryset = queryset.filter(Q(country__icontains=country) | Q(location__icontains=country))

    if location:
        queryset = queryset.filter(Q(location__icontains=location) | Q(country__icontains=location))

    if mode == "remote":
        queryset = queryset.filter(Q(is_remote=True) | Q(work_mode=Opportunity.WorkMode.REMOTE))
    elif mode == Opportunity.WorkMode.ONSITE:
        queryset = queryset.filter(work_mode=Opportunity.WorkMode.ONSITE, is_remote=False)
    elif mode == Opportunity.WorkMode.HYBRID:
        queryset = queryset.filter(work_mode=Opportunity.WorkMode.HYBRID)
    else:
        mode = ""

    if paid == "paid":
        queryset = queryset.filter(is_paid=True)
    elif paid == "unpaid":
        queryset = queryset.filter(is_paid=False)
    else:
        paid = ""

    if deadline == "closing_soon":
        queryset = queryset.filter(deadline__gt=now, deadline__lte=now + timedelta(days=7))
    elif deadline == "this_month":
        queryset = queryset.filter(deadline__gt=now, deadline__lte=now + timedelta(days=30))
    elif deadline == "has_deadline":
        queryset = queryset.filter(deadline__isnull=False, deadline__gt=now)
    elif deadline == "open_ended":
        queryset = queryset.filter(deadline__isnull=True)
    else:
        deadline = ""

    if category:
        queryset = queryset.filter(category__slug=category)

    if sort == "newest":
        queryset = queryset.order_by("-published_at", "-created_at")
    elif sort == "deadline_soon":
        queryset = queryset.order_by(F("deadline").asc(nulls_last=True), "-published_at", "-created_at")
    elif sort == "title":
        queryset = queryset.order_by("title")
    else:
        sort = "featured"
        queryset = queryset.order_by("-is_featured", "-published_at", "-created_at")

    country_choices = sorted(
        {
            c
            for c in base_queryset.exclude(country="")
            .values_list("country", flat=True)
            .distinct()
            .order_by("country")
            if c.lower() != "remote"
        }
    )

    page_obj = Paginator(queryset, 12).get_page(request.GET.get("page"))
    filters = {
        "q": query,
        "type": kind,
        "country": country,
        "location": location,
        "mode": mode,
        "paid": paid,
        "deadline": deadline,
        "category": category,
        "sort": sort,
    }
    filter_params = {k: v for k, v in filters.items() if v and not (k == "sort" and v == "featured")}
    filter_query_string = urlencode(filter_params)
    bookmarked_ids, tracked_applications = _user_opportunity_state(request.user)

    return render(
        request,
        "opportunities/list.html",
        {
            "page_obj": page_obj,
            "opportunities": page_obj.object_list,
            "categories": Category.objects.filter(is_active=True),
            "country_choices": country_choices,
            "filters": filters,
            "filter_query_string": filter_query_string,
            "has_active_filters": bool(filter_params),
            "kind_choices": Opportunity.Kind.choices,
            "bookmarked_ids": bookmarked_ids,
            "tracked_applications": tracked_applications,
        },
    )


def opportunity_detail(request, slug):
    opportunity = get_object_or_404(active_opportunities(), slug=slug)
    bookmarked_ids, tracked_applications = _user_opportunity_state(request.user)
    is_bookmarked = opportunity.id in bookmarked_ids
    application = (
        Application.objects.filter(user=request.user, opportunity=opportunity).first()
        if request.user.is_authenticated
        else None
    )
    related_opportunities = (
        active_opportunities()
        .filter(category=opportunity.category)
        .exclude(pk=opportunity.pk)[:3]
    )
    return render(
        request,
        "opportunities/detail.html",
        {
            "opportunity": opportunity,
            "is_bookmarked": is_bookmarked,
            "application": application,
            "related_opportunities": related_opportunities,
            "bookmarked_ids": bookmarked_ids,
            "tracked_applications": tracked_applications,
        },
    )


def category_detail(request, slug):
    category = get_object_or_404(Category, slug=slug, is_active=True)
    return redirect(f"{reverse('opportunity_list')}?category={category.slug}")


@login_required
def dashboard(request):
    now = timezone.now()
    user_applications = Application.objects.filter(user=request.user).select_related(
        "opportunity", "opportunity__category"
    )
    applications = user_applications[:5]
    active_bookmarks = (
        Bookmark.objects.filter(
            user=request.user,
            opportunity__status=Opportunity.Status.PUBLISHED,
        )
        .filter(Q(opportunity__deadline__isnull=True) | Q(opportunity__deadline__gt=now))
        .select_related("opportunity", "opportunity__category")
    )
    saved_count = active_bookmarks.count()
    saved_opportunities_preview = active_bookmarks[:4]
    application_count = user_applications.count()
    in_progress_count = user_applications.filter(
        status__in=[
            Application.Status.INTERESTED,
            Application.Status.PREPARING,
            Application.Status.APPLIED,
            Application.Status.INTERVIEW,
        ]
    ).count()

    saved_opp_ids = active_bookmarks.values_list("opportunity_id", flat=True)
    tracked_opp_ids = user_applications.values_list("opportunity_id", flat=True)
    upcoming_deadlines = (
        active_opportunities()
        .filter(Q(id__in=saved_opp_ids) | Q(id__in=tracked_opp_ids))
        .filter(deadline__gt=now, deadline__lte=now + timedelta(days=30))
        .order_by("deadline")[:5]
    )

    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    completion_checklist = profile.completion_checklist()
    recommended_opportunities = list(_recommended_opportunities_for_profile(profile, request.user, limit=4))
    bookmarked_ids, tracked_applications = _user_opportunity_state(request.user)

    return render(
        request,
        "opportunities/dashboard.html",
        {
            "applications": applications,
            "saved_count": saved_count,
            "saved_opportunities_preview": saved_opportunities_preview,
            "application_count": application_count,
            "in_progress_count": in_progress_count,
            "upcoming_deadlines": upcoming_deadlines,
            "profile": profile,
            "completion_percentage": profile.completion_percentage,
            "completion_checklist": completion_checklist,
            "recommended_opportunities": recommended_opportunities,
            "bookmarked_ids": bookmarked_ids,
            "tracked_applications": tracked_applications,
        },
    )


@login_required
def saved_opportunities(request):
    bookmarks = (
        Bookmark.objects.filter(
            user=request.user,
            opportunity__status=Opportunity.Status.PUBLISHED,
        )
        .filter(Q(opportunity__deadline__isnull=True) | Q(opportunity__deadline__gt=timezone.now()))
        .select_related("opportunity", "opportunity__category")
    )
    bookmarked_ids = {b.opportunity_id for b in bookmarks}
    _, tracked_applications = _user_opportunity_state(request.user)
    return render(
        request,
        "opportunities/saved.html",
        {
            "bookmarks": bookmarks,
            "bookmarked_ids": bookmarked_ids,
            "tracked_applications": tracked_applications,
        },
    )


@login_required
def application_list(request):
    all_applications = Application.objects.filter(user=request.user).select_related(
        "opportunity", "opportunity__category"
    )
    status_filter = request.GET.get("status", "").strip()
    if status_filter in Application.Status.values:
        applications = all_applications.filter(status=status_filter)
    else:
        status_filter = ""
        applications = all_applications

    counts_map = {
        row["status"]: row["count"]
        for row in all_applications.values("status").annotate(count=Count("id"))
    }
    status_tabs = [
        {
            "value": value,
            "label": label,
            "count": counts_map.get(value, 0),
        }
        for value, label in Application.Status.choices
    ]
    in_progress_count = sum(
        counts_map.get(s, 0)
        for s in (
            Application.Status.INTERESTED,
            Application.Status.PREPARING,
            Application.Status.APPLIED,
            Application.Status.INTERVIEW,
        )
    )
    return render(
        request,
        "opportunities/applications.html",
        {
            "applications": applications,
            "total_count": sum(counts_map.values()),
            "in_progress_count": in_progress_count,
            "status_tabs": status_tabs,
            "active_status": status_filter,
        },
    )


def toggle_bookmark(request, slug):
    if not request.user.is_authenticated:
        detail_url = reverse("opportunity_detail", args=[slug])
        return redirect(f"{reverse('login')}?next={detail_url}")
    if request.method != "POST":
        return HttpResponseForbidden("POST required")
    opportunity = get_object_or_404(active_opportunities(), slug=slug)
    bookmark, created = Bookmark.objects.get_or_create(user=request.user, opportunity=opportunity)
    if not created:
        bookmark.delete()
        messages.info(request, "Removed from your saved opportunities.")
    else:
        messages.success(request, "Opportunity saved to your shortlist.")
    return redirect(_safe_redirect_target(request, reverse("opportunity_detail", args=[slug])))


def track_application(request, slug):
    if not request.user.is_authenticated:
        detail_url = reverse("opportunity_detail", args=[slug])
        return redirect(f"{reverse('login')}?next={detail_url}")
    if request.method != "POST":
        return HttpResponseForbidden("POST required")
    opportunity = get_object_or_404(active_opportunities(), slug=slug)
    application, created = Application.objects.get_or_create(user=request.user, opportunity=opportunity)
    messages.success(
        request,
        "Added to your application tracker." if created else "This opportunity is already in your tracker.",
    )
    return redirect("application_list")


@login_required
def update_application(request, pk):
    application = get_object_or_404(
        Application.objects.select_related("opportunity", "opportunity__category"),
        pk=pk,
        user=request.user,
    )
    form = ApplicationUpdateForm(request.POST or None, instance=application)
    if request.method == "POST" and form.is_valid():
        application = form.save()
        if (
            application.status
            in {Application.Status.APPLIED, Application.Status.INTERVIEW, Application.Status.OFFER}
            and application.applied_at is None
        ):
            application.applied_at = timezone.now()
            application.save(update_fields=["applied_at", "updated_at"])
        messages.success(request, "Application progress updated.")
        return redirect("application_list")
    return render(
        request,
        "opportunities/application_edit.html",
        {"form": form, "application": application},
    )


@login_required
def delete_application(request, pk):
    if request.method != "POST":
        return HttpResponseForbidden("POST required")
    application = get_object_or_404(Application, pk=pk, user=request.user)
    title = application.opportunity.title
    application.delete()
    messages.info(request, f"Removed '{title}' from your application tracker.")
    return redirect("application_list")


@login_required
def profile(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    form = UserProfileForm(request.POST or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        profile = form.save()
        profile.profile_completed = profile.has_meaningful_progress()
        profile.save(update_fields=["profile_completed"])
        messages.success(request, "Your career profile has been saved.")
        return redirect("profile")
    return render(
        request,
        "opportunities/profile.html",
        {
            "form": form,
            "profile": profile,
            "completion_percentage": profile.completion_percentage,
            "completion_checklist": profile.completion_checklist(),
        },
    )
