/* Synchronous pre-paint theme bootstrap (100% CSP 'self' compliant, eliminates startup flash). */
(function () {
  try {
    var stored = "";
    try {
      stored = (window.localStorage.getItem("taxprep_theme") || "").toLowerCase();
    } catch (_) {}
    var theme =
      stored === "dark" || stored === "light"
        ? stored
        : window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
          ? "dark"
          : "light";
    document.documentElement.setAttribute("data-theme", theme);
    document.documentElement.style.backgroundColor = theme === "dark" ? "#0e1526" : "#eef2f7";
  } catch (_) {}
})();
