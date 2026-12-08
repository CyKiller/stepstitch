"use strict";
/*
 * A small console built only on the StepStitch API. No framework, no build step.
 *
 * It reads three routes and writes nothing:
 *   GET /shapes                       the failure queue (admin token)
 *   GET /events                       what changed, polled with a cursor (admin, or an agent with repros)
 *   GET /session/{trace_id}/links     the links on one report (admin, or an agent with repros)
 *
 * The token and the host address live in this page's memory and nowhere else.
 * Every value from the host reaches the page as text or as a DOM node.
 */
(function (root) {
  var PREFIX = "/api/stepstitch/v1";
  var ROUTES = {
    shapes: "/shapes",
    events: "/events",
    links: "/session/{trace_id}/links"
  };
  var PAGE_SIZE = 50;       // events per poll
  var DRAIN_SIZE = 200;     // events per page when catching up (the most the feed allows)
  var DRAIN_PAGES = 25;     // stop catching up after this many pages
  var LINK_LOOKUPS = 25;    // reports whose links are read per refresh in events mode
  var KEEP_EVENTS = 5000;   // events kept in memory in events mode
  var SHOW_EVENTS = 12;     // events shown in the feed panel

  // ---- pure functions (also run by node in the tests) ----

  function isHttpUrl(value) {
    if (typeof value !== "string" || value !== value.trim()) { return false; }
    var url;
    try { url = new URL(value); } catch (e) { return false; }
    return (url.protocol === "http:" || url.protocol === "https:") && url.hostname !== "";
  }

  // Joins the host address, the API prefix and a route. Returns null for an address that
  // is not http or https, so a typo can never send the token somewhere odd.
  function buildUrl(base, route, params, query) {
    if (!isHttpUrl(String(base || "").trim())) { return null; }
    var path = route.replace(/\{(\w+)\}/g, function (_, name) {
      return encodeURIComponent(String((params || {})[name]));
    });
    var origin = new URL(String(base).trim()).origin;
    var pairs = [];
    Object.keys(query || {}).forEach(function (key) {
      if (query[key] !== null && query[key] !== undefined && query[key] !== "") {
        pairs.push(encodeURIComponent(key) + "=" + encodeURIComponent(String(query[key])));
      }
    });
    return origin + PREFIX + path + (pairs.length ? "?" + pairs.join("&") : "");
  }

  // Keeps the cursor you have when a page is empty: the host sends next = null then.
  function nextCursor(current, page) {
    return page && page.next ? page.next : current;
  }

  function linkOf(raw) {
    if (!raw || typeof raw !== "object") { return null; }
    return {
      kind: String(raw.kind || "other"),
      label: String(raw.label || ""),
      url: String(raw.url || ""),
      status: String(raw.status || "")
    };
  }

  // The engineering queue from GET /shapes: every failure that is not fixed yet.
  function queueFromShapes(response) {
    var shapes = (response && response.shapes) || [];
    var rows = shapes.filter(function (s) { return s.stage !== "fixed"; }).map(function (s) {
      return {
        id: String(s.shape_id),
        summary: String(s.plain_summary || s.shape_id),
        stage: String(s.stage || ""),
        count: Number(s.occurrences) || 0,
        app: (s.apps || []).map(function (a) { return String(a.name || a.id); }).join(", "),
        traceId: (s.trace_ids || [])[0] || "",
        link: linkOf(s.newest_link)
      };
    });
    return rows.sort(function (a, b) { return b.count - a.count; });
  }

  // A queue for a credential that cannot read /shapes. The feed names the report, the app
  // and the stage, and nothing else, so each row is a report, not a grouped failure.
  function queueFromEvents(events) {
    var byTrace = {};
    var order = [];
    (events || []).forEach(function (e) {
      var row = byTrace[e.trace_id];
      if (!row) {
        row = byTrace[e.trace_id] = {
          id: String(e.trace_id), traceId: String(e.trace_id), count: 1, link: null,
          app: "", stage: "untriaged", last: "", summary: ""
        };
        order.push(e.trace_id);
      }
      if (e.app_id) { row.app = String(e.app_id); }
      if (e.stage) { row.stage = String(e.stage); }
      row.last = String(e.type || "");
    });
    return order.map(function (id) { return byTrace[id]; })
      .filter(function (r) { return r.stage !== "fixed"; })
      .map(function (r) {
        r.summary = "Report " + r.traceId.slice(0, 8) + ", last event " + r.last;
        return r;
      })
      .reverse();
  }

  // ---- the one place a request is made ----

  function api(state, route, params, query) {
    var url = buildUrl(state.base, route, params, query);
    if (!url) { return Promise.reject(new Error("The host address must start with http:// or https://")); }
    return fetch(url, {
      method: "GET",
      headers: { "Authorization": "Bearer " + state.token, "Accept": "application/json" },
      credentials: "omit",
      cache: "no-store"
    }).then(function (res) {
      if (!res.ok) {
        var err = new Error("The host answered " + res.status);
        err.status = res.status;
        throw err;
      }
      return res.json();
    });
  }

  function explain(err) {
    if (err && err.status === 401) { return "The host did not accept that token (401)."; }
    if (err && err.status === 403) { return "That token may not read this route (403)."; }
    if (err && err.status) { return String(err.message); }
    if (err && err.message && err.message.indexOf("http") === 0) { return err.message; }
    return "Could not reach the host. If this page is on a different origin, the browser " +
      "blocks the answer because the host sends no CORS headers. See the README.";
  }

  // ---- refresh and poll ----

  function drainEvents(state, onPage) {
    var pages = 0;
    function step() {
      return api(state, ROUTES.events, {}, { after: state.cursor, limit: DRAIN_SIZE }).then(function (page) {
        state.cursor = nextCursor(state.cursor, page);
        onPage(page.events || []);
        pages += 1;
        if ((page.events || []).length >= DRAIN_SIZE && pages < DRAIN_PAGES) { return step(); }
        return null;
      });
    }
    return step();
  }

  function loadLinks(state, rows) {
    var open = rows.slice(0, LINK_LOOKUPS);
    return Promise.all(open.map(function (row) {
      return api(state, ROUTES.links, { trace_id: row.traceId }, {}).then(function (body) {
        row.link = linkOf((body.links || [])[0]);
      }, function () { row.link = null; });
    })).then(function () { return rows; });
  }

  function refreshQueue(state) {
    if (state.mode === "shapes") {
      return api(state, ROUTES.shapes, {}, {}).then(queueFromShapes);
    }
    return loadLinks(state, queueFromEvents(state.seen));
  }

  // ---- the page (runs only in a browser) ----

  function startPage(doc) {
    var $ = function (id) { return doc.getElementById(id); };
    var state = null;

    function el(tag, text, className) {
      var node = doc.createElement(tag);
      if (text !== undefined && text !== null) { node.textContent = String(text); }
      if (className) { node.className = className; }
      return node;
    }

    function setStatus(text, bad) {
      var node = $("status");
      node.textContent = text;
      node.className = bad ? "bad" : "";
    }

    function linkNode(link) {
      if (!link) { return el("span", "No link yet", "muted"); }
      var wrap = el("span");
      var label = link.label || link.url;
      if (isHttpUrl(link.url)) {
        var a = el("a", label);
        a.href = link.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        wrap.appendChild(a);
      } else {
        wrap.appendChild(el("span", label + (link.url ? " (" + link.url + ")" : "")));
      }
      wrap.appendChild(el("span", " " + link.kind + ", " + link.status, "muted"));
      return wrap;
    }

    function renderQueue(rows) {
      var body = $("queue-body");
      body.textContent = "";
      $("queue-count").textContent = rows.length + " open";
      if (!rows.length) {
        var empty = el("tr");
        var cell = el("td", "Nothing open.", "muted");
        cell.colSpan = 5;
        empty.appendChild(cell);
        body.appendChild(empty);
        return;
      }
      rows.forEach(function (row) {
        var tr = el("tr");
        var summary = el("td");
        summary.appendChild(el("div", row.summary));
        summary.appendChild(el("div", row.traceId, "muted mono"));
        tr.appendChild(summary);
        tr.appendChild(el("td", row.stage.replace(/_/g, " "), "stage stage-" + row.stage.replace(/[^a-z_]/g, "")));
        tr.appendChild(el("td", row.app));
        tr.appendChild(el("td", row.count, "num"));
        var linkCell = el("td");
        linkCell.appendChild(linkNode(row.link));
        tr.appendChild(linkCell);
        body.appendChild(tr);
      });
    }

    function renderEvents(events) {
      var list = $("events-list");
      events.forEach(function (e) {
        var item = el("li");
        item.appendChild(el("span", e.type, "mono"));
        item.appendChild(el("span", " " + String(e.trace_id).slice(0, 8) + " " + String(e.app_id || ""), "muted"));
        item.appendChild(el("span", " " + String(e.at || ""), "muted mono"));
        list.insertBefore(item, list.firstChild);
      });
      while (list.children.length > SHOW_EVENTS) { list.removeChild(list.lastChild); }
    }

    function stamp(text) { $("polled").textContent = text; }

    function stop() {
      if (state && state.timer) { root.clearInterval(state.timer); }
      state = null;
    }

    function poll() {
      if (!state || state.busy) { return; }
      var mine = state;
      mine.busy = true;
      var changed = false;
      api(mine, ROUTES.events, {}, { after: mine.cursor, limit: PAGE_SIZE }).then(function (page) {
        mine.cursor = nextCursor(mine.cursor, page);
        var events = page.events || [];
        stamp("Last poll " + new Date().toLocaleTimeString() + ", " + events.length + " new");
        if (state !== mine || !events.length) { return null; }
        changed = true;
        renderEvents(events);
        if (mine.mode === "events") { mine.seen = mine.seen.concat(events).slice(-KEEP_EVENTS); }
        return refreshQueue(mine).then(renderQueue);
      }).then(function () {
        if (changed) { setStatus("Updated.", false); }
      }).catch(function (err) {
        setStatus(explain(err), true);
      }).then(function () { mine.busy = false; });
    }

    function connect(base, token, seconds) {
      stop();
      var mine = state = { base: base, token: token, cursor: null, mode: "shapes", seen: [], timer: null, busy: true };
      $("events-list").textContent = "";
      setStatus("Connecting.", false);
      api(mine, ROUTES.shapes, {}, {}).then(function (body) {
        mine.mode = "shapes";
        return queueFromShapes(body);
      }, function (err) {
        if (err && err.status === 403) { mine.mode = "events"; return null; }
        throw err;
      }).then(function (rows) {
        return drainEvents(mine, function (events) {
          if (mine.mode === "events") { mine.seen = mine.seen.concat(events).slice(-KEEP_EVENTS); }
          renderEvents(events.slice(-SHOW_EVENTS));
        }).then(function () {
          return rows || refreshQueue(mine);
        });
      }).then(function (rows) {
        if (state !== mine) { return; }
        renderQueue(rows);
        $("mode").textContent = mine.mode === "shapes"
          ? "Queue from /shapes (admin token)."
          : "Queue from /events and links (this token cannot read /shapes). One row per report.";
        setStatus("Connected.", false);
        stamp("Polling every " + seconds + " seconds.");
        mine.busy = false;
        mine.timer = root.setInterval(poll, seconds * 1000);
      }).catch(function (err) {
        setStatus(explain(err), true);
        stop();
      });
    }

    $("connect-form").addEventListener("submit", function (ev) {
      ev.preventDefault();
      var seconds = Math.min(60, Math.max(5, parseInt($("seconds").value, 10) || 10));
      connect($("base").value.trim(), $("token").value.trim(), seconds);
    });
    $("disconnect").addEventListener("click", function () {
      stop();
      $("token").value = "";
      $("queue-body").textContent = "";
      $("events-list").textContent = "";
      $("queue-count").textContent = "";
      $("mode").textContent = "";
      stamp("");
      setStatus("Disconnected. The token is gone from this page.", false);
    });
    $("refresh").addEventListener("click", function () {
      if (!state) { return; }
      refreshQueue(state).then(renderQueue).catch(function (err) { setStatus(explain(err), true); });
    });

    if (root.location && /^https?:$/.test(root.location.protocol)) {
      $("base").value = root.location.origin;
    }
  }

  var api_ = {
    isHttpUrl: isHttpUrl, buildUrl: buildUrl, nextCursor: nextCursor,
    queueFromShapes: queueFromShapes, queueFromEvents: queueFromEvents
  };

  if (typeof module !== "undefined" && module.exports) { module.exports = api_; }
  if (typeof document !== "undefined") { startPage(document); }
}(typeof window !== "undefined" ? window : globalThis));
