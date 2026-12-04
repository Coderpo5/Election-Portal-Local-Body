"""State names as used on the site, and how the map sources spell them."""
from django.utils.text import slugify

MAP_ALIASES = {
    'andaman-nicobar': 'andaman-nicobar-islands',
    'dadranagarhaveli-damandiu': 'dadra-nagar-haveli-and-daman-diu',
    'orissa': 'odisha',
    'uttarkhand': 'uttarakhand',
}


def state_slug(name):
    slug = slugify(name)
    return MAP_ALIASES.get(slug, slug)
