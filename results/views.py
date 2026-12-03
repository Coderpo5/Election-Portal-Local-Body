from django.shortcuts import render

from .models import Election


def index(request):
    """Serve the single-page results app; all data is loaded from /api/."""
    election = Election.current()
    return render(request, 'results/index.html', {'election': election})
