"""
Start the local aerial image viewer with its configured catalog.
"""

from aerial_viewer.web import create_app


app = create_app()

if __name__ == "__main__":

    app.config["AUTO_RELOAD"] = True
    app.run(host="127.0.0.1", port=5412, debug=False, use_reloader=True, use_debugger=False, reloader_type="stat", exclude_patterns=["*/tests/*", "*/scripts/*", "*/.qa-*/*"])
