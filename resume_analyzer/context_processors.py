from django.conf import settings


def demo_mode(request):
    """Makes DEMO_MODE available in every template."""
    return {"DEMO_MODE": getattr(settings, "DEMO_MODE", False)}