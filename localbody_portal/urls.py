from django.contrib import admin
from django.urls import include, path

admin.site.site_header = 'Election Results - Admin'
admin.site.site_title = 'Election Results Admin'

urlpatterns = [
    path('admin/', admin.site.urls),
    path('local-body/kerala/', include('results.urls')),  # before the page for other states
    path('', include('elections.urls')),
]
