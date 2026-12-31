// The page that turns MIDI files into songs of Totebot heads.
import { $, converter, count, drawDots, kilobytes, readFields, sampleFile, time } from "../shared.js?v={version}";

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


// --- Drawing with dots, like the screen ---

const least = values => values.reduce((a, b) => Math.min(a, b));
const most = values => values.reduce((a, b) => Math.max(a, b));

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

function drawStrips(song) {
  for (const [index, canvas] of document.querySelectorAll("#instruments canvas").entries()) {
    const rows = 8, dot = canvas.clientHeight / rows, columns = Math.floor(canvas.clientWidth / dot);
    if (columns < 1) continue;
    canvas.width = canvas.clientWidth * devicePixelRatio;
    canvas.height = canvas.clientHeight * devicePixelRatio;
    drawDots(canvas.getContext("2d"), dots(song.channels[index].notes, columns, rows, 0, song.ticks), columns, rows, dot * devicePixelRatio);
  }
}

/** How the first seconds of the song look, so each blueprint has its own picture. */
function icon(song) {
  const grid = 24, pitch = 10, margin = 8;
  const canvas = new OffscreenCanvas(grid * pitch + 2 * margin, grid * pitch + 2 * margin);
  const context = canvas.getContext("2d");
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.fillStyle = "#1230c8";
  context.fillRect(margin, margin, grid * pitch, grid * pitch);
  context.translate(margin + 1, margin + 1);
  const notes = chosen(song).flatMap(({ notes }) => notes);
  const first = least(notes.map(([start]) => start));
  const shown = notes.filter(([start]) => start < first + 8 * grid);
  drawDots(context, dots(shown, grid, grid, first, first + 8 * grid), grid, grid, pitch);
  return canvas;
}


// --- The song ---

/** The channels that are ticked. */
function chosen(song) {
  const ticked = [...document.querySelectorAll("#instruments input:checked")].map(({ value }) => Number(value));
  return song.channels.filter(({ channel }) => ticked.includes(channel));
}

let shown = null;  // the song on the screen

function show(song) {
  shown = song;
  $("instruments").replaceChildren(...(song?.channels ?? []).map(({ channel, program, notes }) => {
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
  if (!song) return;
  $("length").textContent = time(song.seconds);
  drawStrips(song);
}

const changed = converter({
  module: "midi",
  reading: "Reading the song",

  async open(file, ask) {
    // It comes back without what some files have before the song
    const midi = new Uint8Array(await file.arrayBuffer());
    return ask("open_song", ["/song.mid"], { write: { "/song.mid": midi }, read: { midi: "/song.mid" } });
  },

  show,

  summary(song) {
    const channels = chosen(song), notes = channels.reduce((sum, { notes }) => sum + notes.length, 0);
    return channels.length ? `${count(notes, "note")}, ${count(channels.length, "instrument")}` : "Choose at least one instrument";
  },

  ready: song => chosen(song).length > 0,

  convert(song, ask) {
    // The fields have the names of the parameters of midi_converter()
    const options = { ...readFields(), channels: chosen(song).map(({ channel }) => channel) };
    return ask("convert", ["/song.mid", JSON.stringify(options), "/blueprint.json"], { write: { "/song.mid": song.midi } });
  },

  result(song, { parts, packet, limit, seconds }) {
    const heads = Object.entries(parts).reduce((sum, [name, n]) => sum + (name.startsWith("TotebotHead") ? n : 0), 0);
    const lines = [
      `It lasts ${time(seconds)} and has ${count(heads, "Totebot head")}, ${count(parts.Timer, "Timer")} and ${count(parts.LogicGate, "logic gate")}.`,
      packet <= limit
        ? `The game places blueprints of up to ${kilobytes(limit)}, and this one has ${kilobytes(packet)}.`
        : `The game won't place it: it has ${kilobytes(packet)} and the limit is ${kilobytes(limit)}. ${readFields().compress ? "Leave out" : "Reuse the repeated passages, or leave out"} some instruments.`,
    ];
    if (song.skipped.length && chosen(song).some(({ channel }) => channel === DRUM_CHANNEL)) {
      lines.push(`These drums have no Totebot sound yet and were left out: ${song.skipped.map(note => DRUMS[note] ?? `note ${note}`).join(", ")}.`);
    }
    return lines;
  },

  icon,

  sample: () => sampleFile("clair-de-lune.mid", "Clair de Lune.mid"),
});

$("instruments").onchange = changed;
new ResizeObserver(() => shown && drawStrips(shown)).observe($("display"));
