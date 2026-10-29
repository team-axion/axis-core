// Content script: isolated world. Same observer.js file, no chrome.debugger, no CDP.
(function () {
  var t0 = performance.now();
  var r = globalThis.axisObserve({});
  var out = {
    ok: true,
    elapsed_ms: +(performance.now() - t0).toFixed(2),
    n: r.elements.length,
    keys: r.elements.map(function (e) { return e.key_src + '|' + (e.vis.ax_included ? 'ax' : 'hid'); }),
    skeleton_hash: r.signature.skeleton_hash,
    ui: r.ui,
    blind_spots: r.blind_spots.map(function (b) { return b.kind; }),
    page_global_visible: typeof window.pageMarker,     // page main-world global: must be 'undefined' here
    has_chrome_debugger: !!(globalThis.chrome && chrome.debugger)
  };
  document.documentElement.setAttribute('data-axis-cs', JSON.stringify(out));
})();
