"""Settings for the unit tests: dj_encore installed the way a project installs it."""


def configure():
    import django
    from django.conf import settings

    if settings.configured:
        return
    settings.configure(
        INSTALLED_APPS=["dj_encore"],
        USE_TZ=True,
        TIME_ZONE="America/Chicago",
        SECRET_KEY="x",
    )
    django.setup()
