from django.contrib import admin
from django.urls import include, path

admin.site.site_header = 'Local Body Election Results - Admin'
admin.site.site_title = 'Election Results Admin'

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('results.urls')),
]
