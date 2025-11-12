from django.urls import path
from .views import index, export_results, admin_categorize, admin_upload_shp_met, admin_update_imoveis

urlpatterns = [
    path("", index, name="index"),
    path("export/", export_results, name="export_results"),
    path("admin/categorize/", admin_categorize, name="admin_categorize"),
    path("admin/upload/", admin_upload_shp_met, name="admin_upload_shp_met"),
    path("admin/update-imoveis/", admin_update_imoveis, name="admin_update_imoveis"),
]