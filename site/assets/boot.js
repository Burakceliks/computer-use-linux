// Runs in <head> before first paint (no defer), kept as a file so the CSP can forbid inline scripts.
// "js" class: only then are elements that animate in hidden up front.
// The saved theme is applied before painting so the page does not flash.
document.documentElement.classList.add("js");
try { var t = localStorage.getItem("nr-theme"); if (t) document.documentElement.dataset.theme = t; } catch (e) {}
