try:
    from .preview import *
except ImportError as error:
    # Only the window needs those packages: the rest of the library works without them
    _missing = error

    def preview(bp):
        raise ImportError('the 3D preview needs more packages: pip install "sm_blueprint_lib[preview]"') from _missing
