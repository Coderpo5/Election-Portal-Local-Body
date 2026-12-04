from django.urls import path, register_converter
from django.views.generic import RedirectView

from . import views
from .home import home
from .models import Election


class KindConverter:
    regex = '|'.join(Election.Kind.values)

    def to_python(self, value):
        return value

    def to_url(self, value):
        return value


register_converter(KindConverter, 'kind')

app_name = 'elections'

# <area> is a state, or "india" for the whole country in parliament elections.
urlpatterns = [
    path('', home, name='home'),
    path('assembly/', views.assembly, name='assembly'),
    path('local-body/', views.local_bodies, name='local-bodies'),
    path('local-body/<slug:area>/', views.local_body, name='local-body'),
    path('parliament/', RedirectView.as_view(url='india/'), name='parliament'),
    path('<kind:kind>/<slug:area>/', views.overview, name='overview'),
    path('<kind:kind>/<slug:area>/constituencies/', views.constituencies, name='constituencies'),
    path('<kind:kind>/<slug:area>/<int:number>/', views.constituency, name='constituency'),
    path('<kind:kind>/<slug:area>/<int:number>/votes/', views.votes, name='votes'),
    path('<kind:kind>/<slug:area>/<int:number>/rounds/', views.rounds, name='rounds'),
]
