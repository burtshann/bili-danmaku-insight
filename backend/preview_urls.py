"""Local-only same-origin preview, using the prebuilt React application."""
from django.conf import settings
from django.conf.urls.static import static
from django.urls import path
from django.views.static import serve
from djangoProject1.urls import urlpatterns as api_urls

dist = settings.BASE_DIR.parent / "frontend" / "dist"
urlpatterns = [
    path("", serve, {"path": "index.html", "document_root": dist}),
    path("preview/check", serve, {"path": "index.html", "document_root": dist}),
    *static("/assets/", document_root=dist / "assets"),
    *static("/img/", document_root=dist / "img"),
    *api_urls,
]
