from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from .forms import ApplicationUpdateForm, UserProfileForm
from .models import Application, Bookmark, Category, Opportunity, UserProfile


def signup(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = UserCreationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        UserProfile.objects.get_or_create(user=user)
        login(request, user)
        messages.success(request, "Welcome to JobSiker. Your career workspace is ready.")
        return redirect("dashboard")
    return render(request, "registration/signup.html", {"form": form})


def active_opportunities():
    return Opportunity.objects.filter(status=Opportunity.Status.PUBLISHED).filter(
        Q(deadline__isnull=True) | Q(deadline__gt=timezone.now())
    ).select_related("category")


def home(request):
    opportunities = active_opportunities()
    return render(request, "opportunities/home.html", {
        "featured_opportunities": opportunities.filter(is_featured=True)[:3],
        "latest_opportunities": opportunities[:6],
        "categories": Category.objects.filter(is_active=True),
        "opportunity_count": opportunities.count(),
        "category_count": Category.objects.filter(is_active=True).count(),
    })


def opportunity_list(request):
    queryset = active_opportunities()
    query = request.GET.get("q", "").strip()
    kind = request.GET.get("type", "").strip()
    country = request.GET.get("country", "").strip()
    mode = request.GET.get("mode", "").strip()
    category = request.GET.get("category", "").strip()
    if query:
        queryset = queryset.filter(Q(title__icontains=query) | Q(organisation__icontains=query) | Q(summary__icontains=query) | Q(description__icontains=query) | Q(location__icontains=query) | Q(category__name__icontains=query))
    if kind in Opportunity.Kind.values:
        queryset = queryset.filter(kind=kind)
    if country and country.lower() != "remote":
        queryset = queryset.filter(country__icontains=country)
    if country.lower() == "remote":
        queryset = queryset.filter(Q(is_remote=True) | Q(work_mode=Opportunity.WorkMode.REMOTE))
    if mode == "remote":
        queryset = queryset.filter(Q(is_remote=True) | Q(work_mode=Opportunity.WorkMode.REMOTE))
    elif mode in {Opportunity.WorkMode.ONSITE, Opportunity.WorkMode.HYBRID}:
        queryset = queryset.filter(work_mode=mode)
    if category:
        queryset = queryset.filter(category__slug=category)
    page_obj = Paginator(queryset, 12).get_page(request.GET.get("page"))
    return render(request, "opportunities/list.html", {
        "page_obj": page_obj, "opportunities": page_obj.object_list,
        "categories": Category.objects.filter(is_active=True),
        "filters": {"q": query, "type": kind, "country": country, "mode": mode, "category": category},
        "kind_choices": Opportunity.Kind.choices,
    })


def opportunity_detail(request, slug):
    opportunity = get_object_or_404(active_opportunities(), slug=slug)
    is_bookmarked = request.user.is_authenticated and Bookmark.objects.filter(user=request.user, opportunity=opportunity).exists()
    application = Application.objects.filter(user=request.user, opportunity=opportunity).first() if request.user.is_authenticated else None
    return render(request, "opportunities/detail.html", {"opportunity": opportunity, "is_bookmarked": is_bookmarked, "application": application})


def category_detail(request, slug):
    category = get_object_or_404(Category, slug=slug, is_active=True)
    return redirect(f"/opportunities/?category={category.slug}")


@login_required
def dashboard(request):
    applications = Application.objects.filter(user=request.user).select_related("opportunity", "opportunity__category")[:5]
    saved_count = Bookmark.objects.filter(
        user=request.user,
        opportunity__status=Opportunity.Status.PUBLISHED,
    ).filter(
        Q(opportunity__deadline__isnull=True)
        | Q(opportunity__deadline__gt=timezone.now())
    ).count()
    application_count = Application.objects.filter(user=request.user).count()
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    return render(request, "opportunities/dashboard.html", {"applications": applications, "saved_count": saved_count, "application_count": application_count, "profile": profile})


@login_required
def saved_opportunities(request):
    bookmarks = Bookmark.objects.filter(
        user=request.user,
        opportunity__status=Opportunity.Status.PUBLISHED,
    ).filter(
        Q(opportunity__deadline__isnull=True)
        | Q(opportunity__deadline__gt=timezone.now())
    ).select_related("opportunity", "opportunity__category")
    return render(request, "opportunities/saved.html", {"bookmarks": bookmarks})


@login_required
def application_list(request):
    applications = Application.objects.filter(user=request.user).select_related("opportunity", "opportunity__category")
    return render(request, "opportunities/applications.html", {"applications": applications})


@login_required
def toggle_bookmark(request, slug):
    if request.method != "POST":
        return HttpResponseForbidden("POST required")
    opportunity = get_object_or_404(active_opportunities(), slug=slug)
    bookmark, created = Bookmark.objects.get_or_create(user=request.user, opportunity=opportunity)
    if not created:
        bookmark.delete()
        messages.info(request, "Removed from your saved opportunities.")
    else:
        messages.success(request, "Opportunity saved.")
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER")
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(next_url)
    return redirect("opportunity_detail", slug=slug)


@login_required
def track_application(request, slug):
    if request.method != "POST":
        return HttpResponseForbidden("POST required")
    opportunity = get_object_or_404(active_opportunities(), slug=slug)
    application, created = Application.objects.get_or_create(user=request.user, opportunity=opportunity)
    messages.success(request, "Added to your application tracker." if created else "This opportunity is already in your tracker.")
    return redirect("application_list")


@login_required
def update_application(request, pk):
    application = get_object_or_404(Application, pk=pk, user=request.user)
    form = ApplicationUpdateForm(request.POST or None, instance=application)
    if request.method == "POST" and form.is_valid():
        application = form.save()
        if application.status == Application.Status.APPLIED and application.applied_at is None:
            application.applied_at = timezone.now()
            application.save(update_fields=["applied_at", "updated_at"])
        messages.success(request, "Application updated.")
        return redirect("application_list")
    return render(request, "opportunities/application_edit.html", {"form": form, "application": application})


@login_required
def profile(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    form = UserProfileForm(request.POST or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        profile = form.save()
        profile.profile_completed = bool(
            profile.headline
            or profile.fields_of_interest
            or profile.skills
            or profile.education
            or profile.experience
        )
        profile.save(update_fields=["profile_completed"])
        messages.success(request, "Your career profile has been saved.")
        return redirect("profile")
    return render(request, "opportunities/profile.html", {"form": form})
