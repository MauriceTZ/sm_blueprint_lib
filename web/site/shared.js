// What both converters have in common: the thread that runs Python, the buttons, the messages and the download.

const { search: VERSION } = new URL(import.meta.url);

export const $ = id => document.getElementById(id);
export const number = value => value.toLocaleString("en");
export const count = (value, name) => `${number(value)} ${name}${value === 1 ? "" : "s"}`;
export const time = seconds => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;
export const kilobytes = bytes => `${number(Math.ceil(bytes / 1024))} KB`;

/** The fields of the options, by name. */
export function readFields() {
  const fields = {};
  for (const { name, type, checked, value, valueAsNumber } of $("options").elements) {
    if (!name) continue;
    if (type === "checkbox") fields[name] = checked;
    else if (type === "number" || type === "range") fields[name] = valueAsNumber;
    else if (type === "color") fields[name] = value.slice(1).toUpperCase();
    else fields[name] = value;
  }
  return fields;
}

/** Draws a grid of dots like the ones of the screen. lit: the places of the ones that are on, row * columns + column. */
export function drawDots(context, lit, columns, rows, pitch, on = "#eaf1ff", off = "rgb(255 255 255 / .09)") {
  const size = Math.max(1, Math.round(pitch * .8));
  for (let row = 0; row < rows; row++) {
    for (let column = 0; column < columns; column++) {
      context.fillStyle = lit.has(row * columns + column) ? on : off;
      context.fillRect(Math.round(column * pitch), Math.round(row * pitch), size, size);
    }
  }
}

/**
 * Runs the page of a converter, that gives what is its own:
 *   module                      the file of web/python that does the work
 *   reading                     what the screen says while a file is opened
 *   open(file, ask)             opens it: what it is, or {problem}
 *   show(item)                  puts it on the screen, or clears it with null
 *   summary(item)               what the screen says when it can be converted
 *   ready(item)                 whether it can
 *   convert(item, ask, now)     converts it: what Python answers. now.say(text) shows a text while it works, and
 *                               now.stopped() tells whether to give up
 *   result(item, answer)        shows it, and returns the lines of text that go under the screen
 *   restore(item)               shows the file again, when there isn't a result or it isn't valid any more
 *   icon(item, answer)          the picture that the blueprint has in the game, a canvas
 *   sample()                    the example, a File
 * An item has at least a name. Returns changed(), to call when something chosen changes and the last blueprint doesn't
 * match it any more.
 */
export function converter({ module, reading, open, show, summary, ready = () => true, convert, result, restore = () => {},
                            icon, sample }) {
  let item = null;       // the file that is open
  let converted = null;  // the answer of the last conversion, until something changes
  let clock = null;      // counts the seconds while it converts
  let turn = 0;          // what comes for an earlier file, or after stopping, is ignored
  let worker, asked, waiting, loaded, broken = false;

  // --- The thread that runs Python ---

  function startWorker() {
    worker?.terminate();
    loaded = false;
    asked = 0;
    waiting = new Map();
    worker = new Worker(new URL(`worker.js${VERSION}&module=${module}`, import.meta.url), { type: "module" });
    worker.onmessage = ({ data }) => {
      if (data.id) {
        waiting.get(data.id)(data);
        waiting.delete(data.id);
      } else if (data.tell) {
        say(data.tell);
      } else if (data.loaded) {
        loaded = true;
        if (clock !== null) say("Converting");
        else if (!item) say(waiting.size ? reading : "Ready");
      } else {
        stop("The converter couldn't be loaded. Check your connection and reload the page.", data.log);
      }
    };
    worker.onerror = ({ message }) => stop("The converter couldn't start. Update your browser and try again.", message);
  }

  /** Nothing can be done until the page is loaded again. */
  function stop(problem, log) {
    broken = true;
    fail({ problem, log }, "Not loaded");
  }

  /** Calls a function of the Python module. files: {write: {path: bytes} before it, read: {name: path} after it}. */
  function ask(call, args, files) {
    return new Promise(resolve => {
      waiting.set(++asked, resolve);
      worker.postMessage({ id: asked, call, args, ...files });
    });
  }

  // --- What is on the page ---

  function say(text) {
    $("status").textContent = text;
  }

  function fail({ problem, bug, log }, status) {
    stopClock();
    $("problem").textContent = problem + (bug ? " Please report it, with the file and the conversion log at the end of the page." : "");
    $("problem").hidden = false;
    showLog(log);
    say(status);
    showControls();
  }

  function startClock() {
    const start = performance.now();
    clock = setInterval(() => $("elapsed").textContent = `, ${Math.floor((performance.now() - start) / 1000)} s`, 1000);
  }

  function stopClock() {
    clearInterval(clock);
    clock = null;
    $("elapsed").textContent = "";
  }

  function showLog(log) {
    $("log").textContent = log ?? "";
    $("details").hidden = !log;
  }

  const chooseFirst = $("choose").textContent;

  function showControls() {
    const converting = clock !== null;
    $("download").hidden = !converted;
    $("next").hidden = !converted;
    // It stays while it converts, so a double click doesn't press the button that would take its place
    $("convert").hidden = !item || Boolean(converted);
    $("convert").disabled = converting || broken || !item || !ready(item);
    $("cancel").hidden = !converting;
    $("choose").textContent = item ? "Choose another file" : chooseFirst;
    $("choose").classList.toggle("main", !item);
    $("choose").disabled = $("sample").disabled = broken;
    $("sample").hidden = Boolean(item);
    $("empty").hidden = Boolean(item);
    $("named").hidden = !item;
    $("result").hidden = !converted;
    $("display").classList.toggle("converting", converting);
  }

  // --- What the person does ---

  async function openFile(file) {
    if (broken) return;
    halt();
    const mine = turn;
    item = converted = null;
    show(null);
    $("title").textContent = file.name;
    $("length").textContent = "";
    $("problem").hidden = true;
    showLog("");
    showControls();
    say(loaded ? reading : "Loading the converter");

    const answer = await open(file, ask).catch(error => ({
      problem: "Your browser can't read this. If it's a folder, choose a file inside of it.", log: String(error) }));
    if (mine !== turn) return;
    if (answer.problem) {
      fail(answer, "This file can't be converted");
      return;
    }
    item = { name: file.name.replace(/\.[^.]+$/, "").replaceAll("_", " ").trim() || "Unnamed", ...answer };
    $("title").textContent = $("name").value = item.name;
    showControls();
    show(item);
    say(summary(item));
    showControls();
  }

  async function start() {
    if (!$("options").reportValidity()) return;
    $("problem").hidden = true;
    startClock();
    say(loaded ? "Converting" : "Loading the converter");
    showControls();
    const mine = turn;
    const answer = await convert(item, ask, { say, stopped: () => mine !== turn }).catch(error => ({
      problem: "The page failed with this file, and it shouldn't.", bug: true, log: error.stack ?? String(error) }));
    if (mine !== turn) return;
    stopClock();
    if (answer.problem) {
      restore(item);
      fail(answer, "Not converted");
      return;
    }
    converted = answer;
    showLog(answer.log);
    say(`Converted: ${count(Object.values(answer.parts).reduce((a, b) => a + b), "part")}`);
    const lines = result(item, answer);
    $("result").replaceChildren(...lines.map(line => Object.assign(document.createElement("p"), { textContent: line })));
    $("result").classList.toggle("problem", answer.packet > answer.limit);
    showControls();
    $("download").focus();
  }

  /** Stops what is being done. A conversion only stops with its whole thread. */
  function halt() {
    const converting = clock !== null;
    turn++;
    stopClock();
    if (converting && waiting.size) startWorker();
  }

  function changed() {
    if (!item) return;
    const converting = clock !== null;
    if (converting) halt();
    if (converting || converted) restore(item);
    converted = null;
    say(summary(item));
    showControls();
  }

  async function download() {
    const name = $("name").value.trim() || item.name;
    const picture = await icon(item, converted).convertToBlob();
    const { problem, log, zip } = await ask("pack", ["/blueprint.json", name, "/icon.png", "/blueprint.zip"],
      { write: { "/icon.png": new Uint8Array(await picture.arrayBuffer()) }, read: { zip: "/blueprint.zip" } });
    if (problem) {
      fail({ problem, log }, "Not downloaded");
      return;
    }
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([zip], { type: "application/zip" }));
    link.download = `${name.replace(/[\\/:*?"<>|]/g, "-")}.zip`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
  }

  $("choose").onclick = () => $("file").click();
  $("file").onchange = ({ target }) => {
    if (target.files[0]) openFile(target.files[0]);
    target.value = "";  // so the same file can be chosen again
  };
  $("sample").onclick = async () => openFile(await sample());
  $("convert").onclick = start;
  $("cancel").onclick = changed;
  $("download").onclick = download;
  $("options").onsubmit = event => event.preventDefault();
  $("options").oninput = changed;

  addEventListener("dragover", event => {
    event.preventDefault();
    $("display").classList.add("over");
  });
  addEventListener("dragleave", ({ relatedTarget }) => {
    if (!relatedTarget) $("display").classList.remove("over");
  });
  addEventListener("drop", event => {
    event.preventDefault();
    $("display").classList.remove("over");
    if (event.dataTransfer.files[0]) openFile(event.dataTransfer.files[0]);
  });

  if (/Linux/.test(navigator.platform) && !/Android/.test(navigator.userAgent)) {
    $("path").textContent = "~/.local/share/Steam/steamapps/compatdata/387990/pfx/drive_c/users/steamuser/AppData/Roaming/Axolot Games/Scrap Mechanic/User";
    $("windows").hidden = true;
    $("linux").hidden = false;
  }
  $("copy").onclick = async () => {
    await navigator.clipboard.writeText($("path").textContent);
    $("copy").textContent = "Copied";
    setTimeout(() => $("copy").textContent = "Copy", 2000);
  };

  startWorker();
  return changed;
}

/** A file of the site, as if the person had chosen it. */
export async function sampleFile(path, name) {
  const answer = await fetch(path + VERSION);
  return new File([await answer.blob()], name, { type: answer.headers.get("content-type") ?? "" });
}
