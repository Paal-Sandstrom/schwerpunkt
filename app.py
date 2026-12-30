import os

from flask import Flask, jsonify, render_template

from routes.api import api_bp

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "schwerpunkt-dev-key")
app.register_blueprint(api_bp)


@app.route("/")
@app.route("/<path:path>")
def spa_shell(path=""):
    if path.startswith("api/"):
        return jsonify({"error": "Not found"}), 404
    return render_template("index.html")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(debug=False, host="0.0.0.0", port=port)
