from fedora_catalog_source import parse_fedora_detail


def test_fedora_detail_extracts_explicit_license_and_maintainers():
    html = """
    <html><head>
      <meta name="description" content="Mozilla Firefox Web browser">
      <meta property="og:image" content="https://packages.fedoraproject.org/static/site-logo.png">
    </head><body>
      <h1>firefox</h1>
      <p>Mozilla Firefox Web browser</p>
      <p>Mozilla Firefox is an open-source web browser, designed for standards compliance.</p>
      <h2>Package Info</h2>
      <ul>
        <li>Upstream: <a href="https://www.mozilla.org/firefox/">Mozilla</a></li>
        <li>License(s): LicenseRef-Callaway-MPLv1.1 OR GPL-2.0-or-later</li>
        <li>Maintainers: stransky, rstrode, kalev</li>
      </ul>
    </body></html>
    """

    result = parse_fedora_detail(html)

    assert result["summary"] == "Mozilla Firefox Web browser"
    assert result["description"].startswith("Mozilla Firefox is an open-source")
    assert result["license"] == "LicenseRef-Callaway-MPLv1.1 OR GPL-2.0-or-later"
    assert result["app_url"] == "https://www.mozilla.org/firefox/"
    assert result["metadata_json"]["fedora_detail"]["maintainers"] == [
        "stransky", "rstrode", "kalev"
    ]
    # A generic Fedora site logo must never be mistaken for an app icon.
    assert result["icon_url"] is None


def test_fedora_detail_extracts_plain_text_upstream_url():
    html = """
    <html><body>
      <h1>firefox</h1>
      <p>Mozilla Firefox Web browser</p>
      <p>Mozilla Firefox is an open-source web browser.</p>
      <h2>Package Info</h2>
      <ul>
        <li>Upstream: https://www.mozilla.org/firefox/</li>
        <li>License(s): MPL-2.0</li>
        <li>Maintainers: example</li>
      </ul>
    </body></html>
    """
    result = parse_fedora_detail(html)
    assert result["app_url"] == "https://www.mozilla.org/firefox/"


def test_fedora_detail_does_not_accept_non_https_plain_text_upstream():
    html = """
    <html><body>
      <p>Package description</p>
      <ul><li>Upstream: http://example.org/project</li></ul>
    </body></html>
    """
    result = parse_fedora_detail(html)
    assert result["app_url"] is None
