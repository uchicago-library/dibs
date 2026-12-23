# ============================================================== -*- python -*-
# @file    adapter.wsgi
# @brief   WSGI adapter for DIBS
# @created 2021-02-01
# @license Please see the file named LICENSE in the project directory
# @website https://github.com/caltechlibrary/dibs
# =============================================================================

# Initial imports. More things are imported later below.

import bottle
from   os import chdir
from   os.path import realpath, dirname
from   sidetrack import log, set_debug
import sys
from   threading import Lock
from   werkzeug.wsgi import get_host

# The following sets the default directory to the current app's directory, so
# that imports and calls to config(...) work as expected.  It also prevents a
# confusing error of the form "FileNotFoundError: No such file or directory:
# '...../adapter.wsgi'" in the Apache or mod_wsgi logs.

app_directory = realpath(dirname(__file__))
sys.path.insert(0, app_directory)
chdir(app_directory)

# Run a preflight check before going much further.

from dibs.preflight import preflight_check
preflight_check()

# If we make it this far, import the core pieces.

from dibs.server import dibs
from dibs.settings import config

# Notes:
#
# 1) In the function dibs_application() below, we set variable "base_url" on
# "dibs" (our application object).  Our application code in dibs/server.py
# relies on this being set.  It's set only once.
#
# 2) Mod_wsgi runs this .wsgi adapter with a clean environment; you cannot pass
# arguments to this wrapper. Mod_wsgi expects that you use a separate config
# file or alternative .wsgi scripts for different run-time configurations.
# That's okay, but it makes it difficult if you want to keep things simple
# and not use multiple adapter files.  So, the approach taken here is to have
# dibs_application(...) do a one-time operation to look for environment
# variables and/or settings.ini values that change some behaviors.  It sets a
# flag and skips that step on subsequent invocations.  This allows us to do
# some configurations based on environment variables and settings.ini files
# (instead of having different .wsgi files for different configurations), yet
# avoid the inefficiency of doing that at every invocation.  Our "run-server"
# script takes advantage of that: it uses mod_wsgi-express's ability to set
# environment variables, and sets debug & verbose options if requested.
#
# 3) Keep in mind that mod_wsgi will normally run multiple processes and/or
# multiple threads (depending on the server configuration), which means this
# module (adapter.wsgi) will be invoked multiple times.

# 4) Bottle 0.13 added a Bottle.__setattr__ that raises AttributeError if an
# attribute is assigned more than once ("Attribute ... already defined. Plugin
# conflict?").  So "base_url" and "_config_done" below must each be assigned
# exactly once -- hence the hasattr() test rather than initializing
# _config_done to False here at the module level.  Since mod_wsgi serves
# requests on multiple threads, the assignments are done under a lock so that
# two concurrent first requests cannot both try to set them.

_config_lock = Lock()

def dibs_application(env, start_response):
    '''DIBS wrapper around Bottle WSGI application.'''
    if not hasattr(dibs, '_config_done'):
        with _config_lock:
            if not hasattr(dibs, '_config_done'):
                # VERBOSE in env overrides RUN_MODE which overrides settings.ini.
                mode = env.get('RUN_MODE', '') or config('RUN_MODE', default = 'normal')
                if env.get('VERBOSE', False) or mode == 'verbose':
                    set_debug(True, '-', show_package = True)
                    log('VERBOSE found in env')

                # Determine our base url and set it once. No sense in computing
                # this on every call, because it won't change while running. Set
                # a custom property on the dibs Bottle object so our server code
                # can read it.
                scheme = env.get('wsgi.url_scheme', '') or env.get('REQUEST_SCHEME', '')
                host   = get_host(env)
                # Note: Werkzeug 3 removed get_script_name(); read SCRIPT_NAME
                # from the environ directly. For ASCII script names this gives
                # the same result.
                path   = env.get('SCRIPT_NAME', '')
                dibs.base_url = f'{scheme}://{host}{path}'
                log(f'dibs.base_url = {dibs.base_url}')

                # Mark this done.
                dibs._config_done = True

    # Now call the real DIBS Bottle server to process the request.
    return dibs(env, start_response)


# Hook in the default WSGI interface application.  Mod_wsgi looks for a
# variable named 'application' unless told otherwise.

application = dibs_application
