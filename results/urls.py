from django.urls import path

from . import api, views

app_name = 'results'

urlpatterns = [
    path('', views.index, name='index'),
    path('api/summary/', api.summary, name='api-summary'),
    path('api/local-bodies/', api.local_body_list, name='api-local-bodies'),
    path('api/local-bodies/<str:code>/', api.local_body_detail, name='api-local-body'),
    path('api/districts/<str:code>/', api.district_detail, name='api-district'),
    path('api/wards/<str:code>/', api.ward_detail, name='api-ward'),
    path('api/fronts/<str:code>/', api.front_detail, name='api-front'),
    path('api/parties/', api.party_list, name='api-parties'),
    path('api/uncontested/', api.uncontested, name='api-uncontested'),
    path('api/search/', api.search, name='api-search'),
]
