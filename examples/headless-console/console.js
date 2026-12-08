"use strict";
/*
 * A small console built only on the StepStitch API. No framework, no build step.
 *
 * It reads three routes and writes nothing:
 *   GET /shapes                       the failure queue (admin token)
 *   GET /events                       what changed, read with a cursor (admin, or an agent with repros)
 *   GET /session/{trace_id}/links     the links on one report (admin, or an agent with repros)
 *
 * The token and the host address live in this page's memory and nowhere else.
 * Every value from the host reaches the page as text or as a DOM node.
 *
 * The control flow sits in makeController, which takes the page's functions as an argument
 * so the same code runs in node under test.
 */
(function (root) {
  var PREFIX = "/api/stepstitch/v1";
  var ROUTES = {
    shapes: "/shapes",
    events: "/events",
    links: "/session/{trace_id}/links"
  };
  var PAGE_SIZE = 200;        // events per request: the most the feed allows
  var SLICE_PAGES = 5;        // pages read in one tick, so the page stays responsive
  var CATCHUP_PAUSE_MS = 30;  // pause between ticks while the feed is being read to its end
  var LINK_LOOKUPS = 25;      // reports whose links are read per refresh in events mode
  var SHOW_EVENTS = 12;       // events shown in the feed panel
  var MAX_WAIT_S = 300;       // longest wait between polls after failures

  // ---- pure functions (also run by node in the tests) ----

  function isHttpUrl(value) {
    if (typeof value !== "string" || value !== value.trim()) { return false; }
    var url;
    try { url = new URL(value); } catch (e) { return false; }
    return (url.protocol === "http:" || url.protocol === "https:") && url.hostname !== "";
  }

  // True for plain http to an address that is not this machine: the token would travel in clear.
  function insecureRemote(base) {
    var text = String(base || "").trim();
    if (!isHttpUrl(text)) { return false; }
    var url = new URL(text);
    if (url.protocol !== "http:") { return false; }
    var host = url.hostname;
    return !(host === "localhost" || /\.localhost$/.test(host) || /^127\./.test(host) || host === "[::1]");
  }

  // Joins the host address, the API prefix and a route. Returns null for an address that
  // is not http or https, so a typo can never send the token somewhere odd. A path in the
  // address is kept, so a host behind a prefix such as /stepstitch works.
  function buildUrl(base, route, params, query) {
    if (!isHttpUrl(String(base || "").trim())) { return null; }
    var path = route.replace(/\{(\w+)\}/g, function (_, name) {
      return encodeURIComponent(String((params || {})[name]));
    });
    var parsed = new URL(String(base).trim());
    var pairs = [];
    Object.keys(query || {}).forEach(function (key) {
      if (query[key] !== null && query[key] !== undefined && query[key] !== "") {
        pairs.push(encodeURIComponent(key) + "=" + encodeURIComponent(String(query[key])));
      }
    });
    return parsed.origin + parsed.pathname.replace(/\/+$/, "") + PREFIX + path +
      (pairs.length ? "?" + pairs.join("&") : "");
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

  // The per-report table for a credential that cannot read /shapes. One event at a time
  // is folded in, so the table never needs the events again. A verified fix stays fixed
  // whatever later events say about its links; only a failed proof reopens it.
  function foldEvent(table, e) {
    var id = String(e.trace_id);
    var row = table.get(id);
    if (!row) {
      row = { id: id, traceId: id, count: 0, link: undefined, app: "", stage: "untriaged",
              last: "", summary: "", proven: false };
      table.set(id, row);
    }
    row.count += 1;
    if (e.app_id) { row.app = String(e.app_id); }
    row.last = String(e.type || "");
    if (e.type === "fix.verified") {
      row.proven = true;
      row.stage = "fixed";
    } else if (e.type === "fix.failed_proof") {
      row.proven = false;
      row.stage = String(e.stage || "fix_failed");
    } else if (!row.proven && e.stage) {
      row.stage = String(e.stage);
    }
  }

  // Open reports, newest first. Fresh copies, so a looked-up link never outlives a refresh.
  function openRows(table) {
    var rows = [];
    table.forEach(function (r) {
      if (r.proven || r.stage === "fixed") { return; }
      rows.push({
        id: r.id, traceId: r.traceId, count: r.count, link: undefined, app: r.app,
        stage: r.stage, last: r.last, proven: false,
        summary: "Report " + r.traceId.slice(0, 8) + ", last event " + r.last
      });
    });
    return rows.reverse();
  }

  // The feed names the report, the app and the stage, and nothing else, so each row is a
  // report, not a grouped failure.
  function queueFromEvents(events) {
    var table = new Map();
    (events || []).forEach(function (e) { foldEvent(table, e); });
    return openRows(table);
  }

  // ---- the one place a request is made ----

  function fail(kind, message, status) {
    var err = new Error(message);
    err.kind = kind;
    if (status) { err.status = status; }
    return err;
  }

  function api(session, route, params, query) {
    var url = buildUrl(session.base, route, params, query);
    if (!url) { return Promise.reject(fail("address", "The host address must start with http:// or https://")); }
    if (session.pageOrigin && new URL(url).origin !== session.pageOrigin) {
      return Promise.reject(fail("origin", "Different origin"));
    }
    return fetch(url, {
      method: "GET",
      headers: { "Authorization": "Bearer " + session.token, "Accept": "application/json" },
      credentials: "omit",
      cache: "no-store"
    }).then(function (res) {
      if (!res.ok) { throw fail("status", "The host answered " + res.status, res.status); }
      return res.json().then(null, function () { throw fail("format", "Not JSON"); });
    }, function () {
      throw fail("network", "Network error");
    });
  }

  // Words for the person at the page. Only a failure to reach a host we never reached
  // mentions CORS, and only as one thing to check.
  function explain(err, reached) {
    var kind = err && err.kind;
    if (kind === "address") { return "The host address must start with http:// or https://."; }
    if (kind === "origin") {
      return "This page may only talk to its own origin (its Content-Security-Policy says " +
        "connect-src 'self'). Serve the page and the API from one origin. See the README.";
    }
    if (err && err.status === 401) { return "The host did not accept that token (401)."; }
    if (err && err.status === 403) { return "That token may not read this route (403)."; }
    if (err && err.status) { return "The host answered " + err.status + "."; }
    if (kind === "format") {
      return "The host answered, but not with JSON. Is a proxy answering with a page? Check the address.";
    }
    if (reached) { return "Lost contact with the host."; }
    return "Could not reach the host. Check the address and that the host is running. " +
      "If this page is on a different origin, the browser also blocks the answer, because " +
      "the host sends no CORS headers. See the README.";
  }

  function loadLinks(session, rows) {
    return Promise.all(rows.slice(0, LINK_LOOKUPS).map(function (row) {
      return api(session, ROUTES.links, { trace_id: row.traceId }, {}).then(function (body) {
        row.link = linkOf((body.links || [])[0]);
      }, function () { /* leave it as "not looked up" */ });
    })).then(function () { return rows; });
  }

  function refreshQueue(session) {
    if (session.mode === "shapes") {
      return api(session, ROUTES.shapes, {}, {}).then(queueFromShapes);
    }
    return loadLinks(session, openRows(session.table));
  }

  // Reads pages of the feed, at most SLICE_PAGES of them. Sets caughtUp when a page comes
  // back short. Returns the newest events it read, for the feed panel.
  function readFeed(session, alive) {
    var pages = 0;
    var recent = [];
    function next() {
      var before = session.cursor;
      return api(session, ROUTES.events, {}, { after: before, limit: PAGE_SIZE }).then(function (page) {
        if (!alive()) { return recent; }
        var events = page.events || [];
        session.cursor = nextCursor(session.cursor, page);
        session.read += events.length;
        if (events.length) { session.dirty = true; }
        if (session.mode === "events") {
          events.forEach(function (e) { foldEvent(session.table, e); });
        }
        recent = recent.concat(events.slice(-SHOW_EVENTS)).slice(-SHOW_EVENTS);
        pages += 1;
        var stuck = events.length > 0 && session.cursor === before;
        if (events.length >= PAGE_SIZE && !stuck) {
          if (pages < SLICE_PAGES) { return next(); }
          session.caughtUp = false;
          return recent;
        }
        session.caughtUp = true;
        return recent;
      });
    }
    return next();
  }

  // ---- the control flow: connect, catch up, poll ----
  //
  // ui has: clear, setStatus(text, bad), setWarning(text), setMode(mode), stamp(text),
  //         renderQueue(rows), renderEvents(events), catchUp(read, hidesQueue), caughtUp().
  // env has: setTimeout, clearTimeout, and optionally pageOrigin.

  function makeController(ui, env) {
    var state = null;

    function live(s) { return state === s && !s.over; }

    function end(s) {
      s.over = true;
      if (s.timer !== null) { env.clearTimeout(s.timer); s.timer = null; }
      if (state === s) { state = null; }
    }

    function delayFor(s) {
      if (!s.caughtUp && s.fails === 0) { return CATCHUP_PAUSE_MS; }
      return Math.min(MAX_WAIT_S, s.seconds * Math.pow(2, Math.min(s.fails, 4))) * 1000;
    }

    function schedule(s) {
      s.timer = env.setTimeout(function () { s.timer = null; return step(s); }, delayFor(s));
    }

    function step(s) {
      if (!live(s) || s.busy) { return Promise.resolve(); }
      s.busy = true;
      var before = s.read;
      var first = !s.synced;
      return readFeed(s, function () { return live(s); }).then(function (recent) {
        if (!live(s)) { return null; }
        var got = s.read - before;
        var recovered = s.failing;
        s.fails = 0;
        s.failing = false;
        s.reached = true;
        if (!s.caughtUp) {
          ui.catchUp(s.read, s.mode === "events");
          ui.stamp("Reading the feed, " + s.read + " events so far.");
          if (recovered) { ui.setStatus("Connected. Reading the feed.", false); }
          return null;
        }
        s.synced = true;
        ui.caughtUp();
        if (!first && recent.length) { ui.renderEvents(recent); }
        var work = s.dirty ? refreshQueue(s).then(function (rows) {
          if (!live(s)) { return false; }
          ui.renderQueue(rows);
          s.dirty = false;
          return true;
        }) : Promise.resolve(false);
        return work.then(function (drew) {
          if (!live(s)) { return; }
          ui.stamp(first
            ? "Caught up after " + s.read + " events. Polling every " + s.seconds + " seconds."
            : "Last poll " + new Date().toLocaleTimeString() + ", " + got + " new");
          if (first || recovered) { ui.setStatus("Connected.", false); }
          else if (got && drew) { ui.setStatus("Updated.", false); }
        });
      }).catch(function (err) {
        if (!live(s)) { return; }
        if (err && (err.status === 401 || err.status === 403)) {
          ui.setStatus("The host refused the token (" + err.status + "). Polling has stopped. " +
            "Connect again with a token it accepts.", true);
          ui.stamp("Polling stopped.");
          end(s);
          return;
        }
        s.fails += 1;
        s.failing = true;
        ui.setStatus(explain(err, s.reached) + " Trying again in " +
          Math.round(delayFor(s) / 1000) + " seconds.", true);
      }).then(function () {
        s.busy = false;
        if (live(s)) { schedule(s); }
      });
    }

    // Each connect has its own session object. Anything that finishes later checks that it
    // is still the current one, so a slow, failed earlier attempt cannot touch a newer one.
    function connect(base, token, seconds) {
      if (state) { end(state); }
      var mine = state = {
        base: String(base || "").trim(), token: String(token || ""), seconds: seconds,
        pageOrigin: env.pageOrigin || null, cursor: null, mode: "shapes", table: new Map(),
        read: 0, caughtUp: false, synced: false, reached: false, ready: false, dirty: false,
        failing: false, fails: 0, timer: null, over: false, busy: false
      };
      ui.clear();
      ui.setWarning(insecureRemote(mine.base)
        ? "This address is plain http on another machine. The token travels unencrypted. Use https."
        : "");
      ui.setStatus("Connecting.", false);
      return api(mine, ROUTES.shapes, {}, {}).then(function (body) {
        return { fallback: false, rows: queueFromShapes(body) };
      }, function (err) {
        if (err && err.status === 403) { return { fallback: true, rows: null }; }
        throw err;
      }).then(function (probe) {
        if (!live(mine)) { return null; }
        mine.reached = true;
        mine.ready = true;
        mine.mode = probe.fallback ? "events" : "shapes";
        ui.setMode(mine.mode);
        if (probe.fallback) { mine.dirty = true; } else { ui.renderQueue(probe.rows); }
        ui.setStatus("Connected. Reading the feed.", false);
        return step(mine);
      }).catch(function (err) {
        if (!live(mine)) { return; }
        ui.setStatus(explain(err, mine.reached), true);
        end(mine);
      });
    }

    function disconnect() { if (state) { end(state); } }

    function refresh() {
      var mine = state;
      if (!mine || !mine.ready || (mine.mode === "events" && !mine.caughtUp)) {
        return Promise.resolve();
      }
      return refreshQueue(mine).then(function (rows) {
        if (live(mine)) { ui.renderQueue(rows); }
      }).catch(function (err) {
        if (live(mine)) { ui.setStatus(explain(err, mine.reached), true); }
      });
    }

    function active() { return state !== null; }

    return { connect: connect, disconnect: disconnect, refresh: refresh, active: active };
  }

  // ---- DOM helpers ----

  function makeEl(doc) {
    return function el(tag, text, className) {
      var node = doc.createElement(tag);
      if (text !== undefined && text !== null) { node.textContent = String(text); }
      if (className) { node.className = className; }
      return node;
    };
  }

  // undefined: not looked up. null: looked up, none. Only http and https become anchors.
  function linkNode(el, link) {
    if (link === undefined) { return el("span", "Link not looked up", "muted"); }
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

  // ---- the page (runs only in a browser) ----

  function startPage(doc) {
    var $ = function (id) { return doc.getElementById(id); };
    var el = makeEl(doc);

    var ui = {
      clear: function () {
        ["events-list", "queue-body", "queue-count", "mode", "polled", "catchup"].forEach(function (id) {
          $(id).textContent = "";
        });
      },
      setStatus: function (text, bad) {
        $("status").textContent = text;
        $("status").className = bad ? "bad" : "";
      },
      setWarning: function (text) { $("warn").textContent = text; },
      stamp: function (text) { $("polled").textContent = text; },
      setMode: function (mode) {
        var events = mode === "events";
        $("queue-h").textContent = events ? "Open reports" : "Open failures";
        $("th-summary").textContent = events ? "Report" : "Failure";
        $("th-count").textContent = events ? "Events" : "Reports";
        $("th-link").textContent = events ? "Link (newest created)" : "Newest link";
        $("mode").textContent = events
          ? "Built from /events and links, because this token cannot read /shapes. One row per report, not per failure."
          : "Read from /shapes (admin token). One row per failure.";
      },
      catchUp: function (read, hidesQueue) {
        $("catchup").textContent = "Catching up: " + read + " events read so far." +
          (hidesQueue ? " This queue is partial, so it is hidden until the feed is read to its end." : "");
        if (hidesQueue) {
          $("queue-body").textContent = "";
          $("queue-count").textContent = "catching up";
        }
      },
      caughtUp: function () { $("catchup").textContent = ""; },
      renderQueue: function (rows) {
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
          linkCell.appendChild(linkNode(el, row.link));
          tr.appendChild(linkCell);
          body.appendChild(tr);
        });
      },
      renderEvents: function (events) {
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
    };

    var pageOrigin = root.location && /^https?:$/.test(root.location.protocol) ? root.location.origin : null;
    var controller = makeController(ui, {
      setTimeout: function (fn, ms) { return root.setTimeout(fn, ms); },
      clearTimeout: function (id) { root.clearTimeout(id); },
      pageOrigin: pageOrigin
    });

    function submit() {
      var seconds = Math.min(60, Math.max(5, parseInt($("seconds").value, 10) || 10));
      controller.connect($("base").value.trim(), $("token").value.trim(), seconds);
    }
    $("connect").addEventListener("click", submit);
    ["base", "token", "seconds"].forEach(function (id) {
      $(id).addEventListener("keydown", function (ev) { if (ev.key === "Enter") { submit(); } });
    });
    $("disconnect").addEventListener("click", function () {
      controller.disconnect();
      $("token").value = "";
      ui.clear();
      ui.setWarning("");
      ui.setStatus("Disconnected. The token is gone from this page.", false);
    });
    $("refresh").addEventListener("click", function () { controller.refresh(); });

    if (pageOrigin) { $("base").value = pageOrigin; }
  }

  var exported = {
    isHttpUrl: isHttpUrl, insecureRemote: insecureRemote, buildUrl: buildUrl,
    nextCursor: nextCursor, queueFromShapes: queueFromShapes, queueFromEvents: queueFromEvents,
    explain: explain, makeController: makeController, makeEl: makeEl, linkNode: linkNode
  };

  if (typeof module !== "undefined" && module.exports) { module.exports = exported; }
  if (typeof document !== "undefined") { startPage(document); }
}(typeof window !== "undefined" ? window : globalThis));
