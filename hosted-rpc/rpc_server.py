"""Hosted Tryton RPC server over a seeded DB. usage: rpc_server.py ROOT DB PORT"""
import os, sys
root, db, port = sys.argv[1:4]
os.environ.update(TRYTOND_DATABASE_URI="sqlite://", TRYTOND_DATABASE__PATH=root)
from trytond.wsgi import app
from werkzeug.serving import run_simple
run_simple("127.0.0.1", int(port), app, threaded=False)
