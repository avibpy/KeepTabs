"""Static CodeQL path-injection specimen. Never import, execute or deploy."""

from flask import Flask, Response, request, send_file

app = Flask(__name__)


@app.route("/__static_probe__")
def static_probe() -> Response:
    return send_file(request.args["path"])
