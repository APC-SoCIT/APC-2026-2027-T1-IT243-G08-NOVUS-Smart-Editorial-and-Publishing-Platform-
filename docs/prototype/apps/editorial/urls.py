from django.urls import path
from rest_framework.routers import DefaultRouter

from .pending import PendingActionsView
from .views import ArticleImageViewSet, ArticleViewSet, CategoryViewSet

router = DefaultRouter()
router.register("articles", ArticleViewSet, basename="article")
router.register("images", ArticleImageViewSet, basename="article-image")
router.register("categories", CategoryViewSet, basename="category")

urlpatterns = [
    path("pending-actions/", PendingActionsView.as_view(), name="pending-actions"),
] + router.urls
