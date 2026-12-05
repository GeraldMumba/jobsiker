from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from .forms import ApplicationUpdateForm, UserProfileForm
from .models import Application, Bookmark, Category, Opportunity, UserProfile


def active_opportunities():
    return Opportunity.objects.filter(status=Opportunity.Status.PUBLISHED).filter(
        Q(deadline__isnull=True) | Q(deadline__gt=timezone.now())
    ).select_related("category")


def home(request):
    opportunities = active_opportunities()
    featured = opportunities.filter(is_featured=True)[:3]
    latest = opportunities[:6]
    categories = Category.objects.filter(is_active=True)
    context = {
        "featured_opportunities": featured,
        "latest_opportunities": latest,
        "categories": categories,
        "opportunity_count": opportunities.count(),
        "category_count": categories.count(),
    }
    return render(request, "opportunities/home.html", context)


def opportunity_list(request):
    queryset = active_opportunities()
    query = request.GET.get("q", "").strip()
    kind = request.GET.get("type", "").strip()
    country = request.GET.get("country", "").strip()
    mode = request.GET.get("mode", "").strip()
    category = request.GET.get("category", "").strip()

    if query:
        queryset = queryset.filter(
            Q(title__icontains=query) | Q(organisation__icontains=query) |
            Q(summary__icontains=query) | Q(description__icontains=query) |
            Q(location__icontains=query) | Q(category__name__icontains=query)
        )
    if kind in Opportunity.Kind.values:
        queryset = queryset.filter(kind=kind)
    if country:
        queryset = queryset.filter(country__icontains=country)
    if mode == "remote":
        queryset = queryset.filter(Q(is_remote=True) | Q(work_mode=Opportunity.WorkMode.REMOTE))
    elif mode in {Opportunity.WorkMode.ONSITE, Opportunity.WorkMode.HYBRID}:
        queryset = queryset.filter(work_mode=mode)
    if category:
        queryset = queryset.filter(category__slug=category)

    paginator = Paginator(queryset, 12)
    page_obj = paginator.get_page(request.GET.get("page"))
    context = {
        "page_obj": page_obj,
        "opportunities": page_obj.object_list,
        "categories": Category.objects.filter(is_active=True),
        "filters": {"q": query, "type": kind, "country": country, "mode": mode, "category": category},
        "kind_choices": Opportunity.Kind.choices,
    }
    return render(request, "opportunities/list.html", context)


def opportunity_detail(request, slug):
    opportunity = get_object_or_404(active_opportunities(), slug=slug)
    is_bookmarked = request.user.is_authenticated and Bookmark.objects.filter(user=request.user, opportunity=opportunity).exists()
    application = None
    if request.user.is_authenticated:
        application = Application.objects.filter(user=request.user, opportunity=opportunity).first()
    return render(request, "opportunities/detail.html", {
        "opportunity": opportunity, "is_bookmarked": is_bookmarked, "application": application,
    })


def category_detail(request, slug):
    category = get_object_or_404(Category, slug=slug, is_active=True)
    return redirect(f"/opportunities/?category={category.slug}")


@login_required
def dashboard(request):
    applications = Application.objects.filter(user=request.user).select_related("opportunity", "opportunity__category")[:5]
    saved_count = Bookmark.objects.filter(user=request.user).count()
    application_count = Application.objects.filter(user=request.user).count()
    try:
        profile = request.user.career_profile
    except UserProfile.DoesNotExist:
        profile = UserProfile.objects.create(user=request.user)
    return render(request, "opportunities/dashboard.html", {
        "applications": applications, "saved_count": saved_count, "application_count": application_count,
        "profile": profile,
    })


@login_required
def saved_opportunities(request):
    bookmarks = Bookmark.objects.filter(user=request.user).select_related("opportunity", "opportunity__category")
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
    return redirect(request.POST.get("next") or "opportunity_detail", slug=slug) if request.POST.get("next") == "detail" else redirect(request.META.get("HTTP_REFERER", "opportunity_list"))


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
    if request.method == "POST":
        form = ApplicationUpdateForm(request.POST, instance=application)
        if form.is_valid():
            form.save()
            messages.success(request, "Application updated.")
            return redirect("application_list")
    else:
        form = ApplicationUpdateForm(instance=application)
    return render(request, "opportunities/application_edit.html", {"form": form, "application": application})


@login_required
def profile(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    if request.method == "POST":
        form = UserProfileForm(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, "Your career profile has been saved.")
            return redirect("profile")
    else:
        form = UserProfileForm(instance=profile)
    return render(request, "opportunities/profile.html", {"form": form})
