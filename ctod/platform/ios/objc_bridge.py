"""rubicon-objc, copied into the app by deploy.sh (see PLAT.md)."""

import sys


def import_rubicon():
    # When rubicon is copied into the app without its .dist-info, its __init__ fails to read
    # the package version; a stand-in setuptools_scm satisfies that lookup.
    import types

    added = "setuptools_scm" not in sys.modules
    if added:
        shim = types.ModuleType("setuptools_scm")
        shim.get_version = lambda *args, **kwargs: "0+vendored"
        sys.modules["setuptools_scm"] = shim
    try:
        import rubicon.objc as objc
    finally:
        if added:
            del sys.modules["setuptools_scm"]
    return objc
