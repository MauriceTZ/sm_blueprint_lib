// What the person sees and does. worker.js does the work.

const VERSION = new URL(import.meta.url).search;
const $ = id => document.getElementById(id);

// General MIDI, short enough for the screen
const INSTRUMENTS = ("Grand Piano,Bright Piano,Electric Grand,Honky-tonk Piano,Electric Piano 1,Electric Piano 2,Harpsichord," +
  "Clavinet,Celesta,Glockenspiel,Music Box,Vibraphone,Marimba,Xylophone,Tubular Bells,Dulcimer,Drawbar Organ," +
  "Percussive Organ,Rock Organ,Church Organ,Reed Organ,Accordion,Harmonica,Tango Accordion,Nylon Guitar,Steel Guitar," +
  "Jazz Guitar,Clean Guitar,Muted Guitar,Overdriven Guitar,Distortion Guitar,Guitar Harmonics,Acoustic Bass," +
  "Fingered Bass,Picked Bass,Fretless Bass,Slap Bass 1,Slap Bass 2,Synth Bass 1,Synth Bass 2,Violin,Viola,Cello," +
  "Contrabass,Tremolo Strings,Pizzicato Strings,Orchestral Harp,Timpani,String Ensemble 1,String Ensemble 2," +
  "Synth Strings 1,Synth Strings 2,Choir Aahs,Voice Oohs,Synth Choir,Orchestra Hit,Trumpet,Trombone,Tuba," +
  "Muted Trumpet,French Horn,Brass Section,Synth Brass 1,Synth Brass 2,Soprano Sax,Alto Sax,Tenor Sax,Baritone Sax," +
  "Oboe,English Horn,Bassoon,Clarinet,Piccolo,Flute,Recorder,Pan Flute,Blown Bottle,Shakuhachi,Whistle,Ocarina," +
  "Square Lead,Sawtooth Lead,Calliope Lead,Chiff Lead,Charang Lead,Voice Lead,Fifths Lead,Bass + Lead,New Age Pad," +
  "Warm Pad,Polysynth Pad,Choir Pad,Bowed Pad,Metallic Pad,Halo Pad,Sweep Pad,Rain,Soundtrack,Crystal,Atmosphere," +
  "Brightness,Goblins,Echoes,Sci-fi,Sitar,Banjo,Shamisen,Koto,Kalimba,Bagpipe,Fiddle,Shanai,Tinkle Bell,Agogo," +
  "Steel Drums,Woodblock,Taiko Drum,Melodic Tom,Synth Drum,Reverse Cymbal,Guitar Fret Noise,Breath Noise,Seashore," +
  "Bird Tweet,Telephone Ring,Helicopter,Applause,Gunshot").split(",");
const DRUM_CHANNEL = 9;
// The drums that PERCUSSION_TABLE of midi_converter.py doesn't have
const DRUMS = {
  29: "Scratch Push", 30: "Scratch Pull", 32: "Square Click", 33: "Metronome Click", 34: "Metronome Bell",
  58: "Vibraslap", 65: "High Timbale", 71: "Short Whistle", 72: "Long Whistle", 73: "Short Guiro", 74: "Long Guiro",
  75: "Claves", 76: "High Wood Block", 77: "Low Wood Block", 79: "Open Cuica", 81: "Open Triangle", 83: "Jingle Bell",
  84: "Bell Tree", 85: "Castanets", 86: "Mute Surdo", 87: "Open Surdo",
};

let song = null;       // the file (name, midi) and what converter.py says about it
let converted = null;  // the answer of the last conversion, until something changes
let clock = null;      // counts the seconds while it converts
let turn = 0;          // the answers that come for an earlier file are ignored


// --- The worker ---

let worker, asked, waiting;
let loaded = false, broken = false;

function startWorker() {
  worker?.terminate();
  loaded = false;
  asked = 0;
  waiting = new Map();
  worker = new Worker(new URL("worker.js" + VERSION, import.meta.url), { type: "module" });
  worker.onmessage = ({ data }) => {
    if (data.id) {
      waiting.get(data.id)(data);
      waiting.delete(data.id);
    } else if (data.loaded) {
      loaded = true;
      if (!song) say(waiting.size ? "Reading the song" : "Ready");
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

function ask(action, input) {
  return new Promise(resolve => {
    waiting.set(++asked, resolve);
    worker.postMessage({ id: asked, action, ...input });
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

function showControls() {
  const converting = clock !== null;
  $("download").hidden = !converted;
  $("next").hidden = !converted;
  // It stays while it converts, so a double click doesn't press the button that would take its place
  $("convert").hidden = !song || Boolean(converted);
  $("convert").disabled = converting || broken || !chosenChannels().length;
  $("cancel").hidden = !converting;
  $("choose").textContent = song ? "Choose another file" : "Choose a MIDI file";
  $("choose").classList.toggle("main", !song);
  $("choose").disabled = $("sample").disabled = broken;
  $("sample").hidden = Boolean(song);
  $("empty").hidden = Boolean(song);
  $("named").hidden = !song;
  $("result").hidden = !converted;
  $("display").classList.toggle("converting", converting);
}

const time = seconds => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;
const number = value => value.toLocaleString("en");
const count = (value, name) => `${number(value)} ${name}${value === 1 ? "" : "s"}`;

function showSong() {
  $("title").textContent = $("name").value = song.name;
  $("length").textContent = time(song.seconds);
  $("instruments").replaceChildren(...song.channels.map(({ channel, program, notes }) => {
    const row = document.createElement("li");
    row.innerHTML = `<label><input type="checkbox" checked><span class="name"></span>
      <span class="strip"><canvas></canvas></span><span class="count"></span></label>`;
    const name = channel === DRUM_CHANNEL ? "Drums" : INSTRUMENTS[program];
    row.querySelector("input").value = channel;
    row.querySelector("input").ariaLabel = `${name}, ${count(notes.length, "note")}`;
    row.querySelector(".name").textContent = name;
    row.querySelector(".count").textContent = notes.length;
    return row;
  }));
  drawStrips();
  showNotes();
}

function showNotes() {
  const channels = chosenChannels();
  const notes = song.channels.reduce((sum, { channel, notes }) => sum + (channels.includes(channel) ? notes.length : 0), 0);
  say(channels.length ? `${count(notes, "note")}, ${count(channels.length, "instrument")}` : "Choose at least one instrument");
}

function showResult({ parts, packet, limit, seconds }) {
  const total = Object.values(parts).reduce((a, b) => a + b);
  const heads = Object.entries(parts).reduce((sum, [name, n]) => sum + (name.startsWith("TotebotHead") ? n : 0), 0);
  say(`Converted: ${count(total, "part")}`);
  const lines = [`It lasts ${time(seconds)} and has ${count(heads, "Totebot head")}, ${count(parts.Timer, "Timer")} and ${count(parts.LogicGate, "logic gate")}.`];
  const size = `${number(Math.ceil(packet / 1024))} KB`, largest = `${number(limit / 1024)} KB`;
  lines.push(packet <= limit
    ? `The game places blueprints of up to ${largest}, and this one has ${size}.`
    : `The game won't place it: it has ${size} and the limit is ${largest}. ${readOptions().compress ? "Leave out" : "Reuse the repeated passages, or leave out"} some instruments.`);
  if (song.skipped.length && chosenChannels().includes(DRUM_CHANNEL)) {
    lines.push(`These drums have no Totebot sound yet and were left out: ${song.skipped.map(note => DRUMS[note] ?? `note ${note}`).join(", ")}.`);
  }
  $("result").replaceChildren(...lines.map(line => Object.assign(document.createElement("p"), { textContent: line })));
  $("result").classList.toggle("problem", packet > limit);
}


// --- Drawing with dots, like the screen ---

const least = values => values.reduce((a, b) => Math.min(a, b));
const most = values => values.reduce((a, b) => Math.max(a, b));

const LIT = "#eaf1ff", UNLIT = "rgb(255 255 255 / .09)", BLUE = "#1230c8";

/** Which dots of a grid light up for some notes [start, end, note], in the ticks from `first` to `last`. */
function dots(notes, columns, rows, first, last) {
  const pitches = notes.map(([, , note]) => note);
  const low = least(pitches), high = most(pitches);
  const lit = new Set();
  for (const [start, end, note] of notes) {
    // One row for each semitone while they fit, in the middle
    const spread = high - low + 1;
    const row = spread <= rows ? Math.floor((rows + spread) / 2) - 1 - (note - low) : rows - 1 - Math.floor((note - low) * rows / spread);
    const from = Math.floor((start - first) * columns / (last - first));
    const to = Math.max(from + 1, Math.floor((end - first) * columns / (last - first)));
    for (let column = Math.max(0, from); column < Math.min(columns, to); column++) lit.add(row * columns + column);
  }
  return lit;
}

function drawDots(context, lit, columns, rows, pitch) {
  const size = Math.max(1, Math.round(pitch * .8));
  for (let row = 0; row < rows; row++) {
    for (let column = 0; column < columns; column++) {
      context.fillStyle = lit.has(row * columns + column) ? LIT : UNLIT;
      context.fillRect(Math.round(column * pitch), Math.round(row * pitch), size, size);
    }
  }
}

function drawStrips() {
  for (const [index, canvas] of document.querySelectorAll("#instruments canvas").entries()) {
    const rows = 8, dot = canvas.clientHeight / rows, columns = Math.floor(canvas.clientWidth / dot);
    if (columns < 1) continue;
    canvas.width = canvas.clientWidth * devicePixelRatio;
    canvas.height = canvas.clientHeight * devicePixelRatio;
    drawDots(canvas.getContext("2d"), dots(song.channels[index].notes, columns, rows, 0, song.ticks), columns, rows, dot * devicePixelRatio);
  }
}

/** The picture of the blueprint in the game: how its first seconds look, so each song has its own. */
async function drawIcon() {
  const grid = 24, pitch = 10, margin = 8;
  const canvas = new OffscreenCanvas(grid * pitch + 2 * margin, grid * pitch + 2 * margin);
  const context = canvas.getContext("2d");
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.fillStyle = BLUE;
  context.fillRect(margin, margin, grid * pitch, grid * pitch);
  context.translate(margin + 1, margin + 1);
  const channels = chosenChannels();
  const notes = song.channels.filter(({ channel }) => channels.includes(channel)).flatMap(({ notes }) => notes);
  const first = least(notes.map(([start]) => start));
  const shown = notes.filter(([start]) => start < first + 8 * grid);
  drawDots(context, dots(shown, grid, grid, first, first + 8 * grid), grid, grid, pitch);
  return new Uint8Array(await (await canvas.convertToBlob()).arrayBuffer());
}


// --- What the person does ---

function chosenChannels() {
  return [...document.querySelectorAll("#instruments input:checked")].map(({ value }) => Number(value));
}

/** The parameters of midi_converter(): each field has the name of its own. */
function readOptions() {
  const options = { channels: chosenChannels() };
  for (const { name, type, checked, value, valueAsNumber } of $("options").elements) {
    if (type === "checkbox") options[name] = checked;
    if (type === "number") options[name] = valueAsNumber;
    if (type === "color") options[name] = value.slice(1).toUpperCase();
  }
  return options;
}

async function openSong(file) {
  if (broken) return;
  if (clock !== null) startWorker();
  stopClock();
  const mine = ++turn;
  song = converted = null;
  $("instruments").replaceChildren();
  $("length").textContent = "";
  $("title").textContent = file.name;
  $("problem").hidden = true;
  showLog("");
  showControls();
  say(loaded ? "Reading the song" : "Loading the converter");

  const midi = new Uint8Array(await file.arrayBuffer());
  const answer = await ask("open", { midi });
  if (mine !== turn) return;
  if (answer.problem) {
    fail(answer, "This file can't be converted");
    return;
  }
  song = { ...answer, midi, name: file.name.replace(/\.[^.]+$/, "").replaceAll("_", " ").trim() || "Song" };
  showSong();
  showControls();
}

async function convert() {
  if (!$("options").reportValidity()) return;
  $("problem").hidden = true;
  startClock();
  say("Converting");
  showControls();
  const mine = turn;
  const answer = await ask("convert", { options: readOptions() });
  if (mine !== turn) return;
  stopClock();
  if (answer.problem) {
    fail(answer, "Not converted");
    return;
  }
  converted = answer;
  showLog(answer.log);
  showResult(answer);
  showControls();
  $("download").focus();
}

/** A conversion can only be stopped with the whole worker. The new one has to open the song again. */
function cancel() {
  turn++;
  stopClock();
  startWorker();
  ask("open", { midi: song.midi });
  showNotes();
  showControls();
}

/** The blueprint no longer matches what is chosen. */
function changed() {
  if (!song) return;
  if (clock !== null) cancel();
  converted = null;
  showNotes();
  showControls();
}

async function download() {
  const name = $("name").value.trim() || song.name;
  const { problem, log, zip } = await ask("pack", { name, icon: await drawIcon() });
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
  if (target.files[0]) openSong(target.files[0]);
  target.value = "";  // so the same file can be chosen again
};
$("sample").onclick = async () => {
  const answer = await fetch("clair-de-lune.mid" + VERSION);
  openSong(new File([await answer.blob()], "Clair de Lune.mid"));
};
$("convert").onclick = convert;
$("cancel").onclick = cancel;
$("download").onclick = download;
$("options").onsubmit = event => event.preventDefault();
$("options").oninput = changed;
$("instruments").onchange = changed;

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
  if (event.dataTransfer.files[0]) openSong(event.dataTransfer.files[0]);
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

new ResizeObserver(() => song && drawStrips()).observe($("display"));
startWorker();
