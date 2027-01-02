// The page that turns videos, GIFs and pictures into TVs of Digital Signs.
import { $, converter, count, kilobytes, number, readFields, sampleFile, time } from "../shared.js?v={version}";

// As in sign_pixels.py and sign_video.py, in blocks: a pixel, one that is solid, and the black around the picture
const PIXEL_BLOCKS = [.1075, .1000347];
const SOLID_BLOCKS = [.0895833, .1000347];
const MARGIN = .3;

const once = (target, event) => new Promise(resolve => target.addEventListener(event, resolve, { once: true }));
const video = $("video");
const RATES = [...$("options").elements.frame_ticks.options].map(({ value }) => 40 / value);  // frames per second


// --- What is on the screen ---

let shown = null;  // the file that is open
let run = null;    // plays the TV, once it's made
let coming = 0;    // the animation frame that it asked for
let paused = matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Shows one of the three: "video", "picture" or "tv". */
function view(id) {
  cancelAnimationFrame(coming);
  for (const name of ["video", "picture", "tv"]) $(name).hidden = name !== id;
  $("view").hidden = !id;
  $("view").dataset.shows = id;
  $("compare").textContent = id === "tv" ? "Show the original" : "Show the result";
  $("pause").textContent = paused ? "Play" : "Pause";
  $("pause").hidden = !shown?.seconds || id === "picture";
  if (id === "video" && !paused) video.play().catch(() => {});
  else video.pause();
  if (id === "tv") run();
}

const viewOriginal = () => view(shown.bytes ? "picture" : "video");

function show(clip) {
  if (shown) URL.revokeObjectURL(shown.url);
  shown = clip;
  view(null);
  $("compare").hidden = true;
  $("blocks").textContent = "";
  if (!clip) return;
  $("length").textContent = clip.seconds ? time(clip.seconds) : "";
  $("view").style.setProperty("--ratio", clip.width / clip.height);
  $("times").disabled = !clip.seconds;
  if (clip.seconds) {
    const { start, duration } = $("options").elements, tenths = Math.ceil(clip.seconds * 10 - 1e-6);
    start.value = 0;
    start.max = (tenths - 1) / 10;
    duration.value = Math.min(10, tenths / 10);
  }
  if (clip.bytes) $("picture").src = clip.url;
  viewOriginal();
}

/** Gets the TV ready to play its pictures, as they look in the game. */
function makeTV(clip, { look, order, ticks }) {
  const { cols, rows } = sizeOf(clip);
  const canvas = $("tv"), context = canvas.getContext("2d");
  canvas.width = cols;
  canvas.height = rows;
  const pictures = [];
  for (let from = 0; from < look.length;) {
    const picture = new ImageData(cols, rows);
    for (let to = 0; to < picture.data.length; to += 4) {
      for (let channel = 0; channel < 3; channel++) picture.data[to + channel] = look[from++];
      picture.data[to + 3] = 255;
    }
    pictures.push(picture);
  }
  let elapsed = 0, last = null;
  run = () => {
    const began = performance.now() - elapsed;
    (function next() {
      elapsed = performance.now() - began;
      const now = order[Math.floor(elapsed / 25 / ticks) % order.length];
      if (now !== last) context.putImageData(pictures[now], 0, 0);
      last = now;
      if (!paused) coming = requestAnimationFrame(next);
    })();
  };
}


// --- Reading the file ---

/** The size of the picture in pixels, and the one of a pixel in blocks: they aren't quite square. */
function sizeOf({ width, height }) {
  const { cols, solid } = readFields(), pixel = solid ? SOLID_BLOCKS : PIXEL_BLOCKS;
  return { cols, rows: Math.max(1, Math.round(cols * height / width * pixel[0] / pixel[1])), pixel };
}

let failed;  // settles if the video that is open can't go on, because its file is damaged

async function load(url) {
  failed = once(video, "error");
  video.src = url;
  await Promise.race([once(video, "loadeddata"), failed]);
}

async function seek(seconds) {
  const arrived = once(video, "seeked");
  video.currentTime = seconds;
  await Promise.race([arrived, failed]);
}

async function open(file, ask) {
  const url = URL.createObjectURL(file);
  if (!file.type.startsWith("image/")) {
    await load(url);
    if (!video.error) {
      if (!video.videoWidth) return { problem: "This file has sound, but no picture. Choose a video, a GIF or a picture." };
      if (video.duration === Infinity) {  // recorded by a browser: it only finds out how long it is by going to the end
        const found = once(video, "durationchange");
        await seek(1e9);
        await Promise.race([found, failed]);
      }
      const seconds = video.duration;
      await seek(0);
      return { url, width: video.videoWidth, height: video.videoHeight, seconds };
    }
    if (file.size > 200e6) {
      return { problem: "Your browser can't play this video. Convert it to MP4 (H.264) and try with the new file." };
    }
  }
  const openPicture = async bytes => {
    const answer = await ask("open_picture", ["/source"], { write: { "/source": bytes } });
    return answer.problem ? answer : { ...answer, url, bytes };
  };
  const answer = await openPicture(new Uint8Array(await file.arrayBuffer()));
  if (!answer.unknown) return answer;
  const png = await asPNG(url).catch(() => null);
  return png ? openPicture(png) : answer;
}

/** A picture that only the browser knows how to read, such as AVIF. */
async function asPNG(url) {
  const picture = new Image();
  picture.src = url;
  await picture.decode();
  const canvas = new OffscreenCanvas(picture.naturalWidth, picture.naturalHeight);
  canvas.getContext("2d").drawImage(picture, 0, 0);
  return new Uint8Array(await (await canvas.convertToBlob()).arrayBuffer());
}

/** The frames of a part of the video, RGBA one after another. If it's stopped before the end, or can't get there, null. */
async function readFrames(clip, { start, duration, frame_ticks }, width, height, { say, stopped }) {
  const which = [start, duration, frame_ticks, width, height].join();
  if (clip.which === which) return clip.frames;
  view("video");
  video.pause();
  const step = frame_ticks / 40, total = Math.max(1, Math.ceil(duration / step - 1e-6)), size = width * height * 4;
  const context = new OffscreenCanvas(width, height).getContext("2d", { willReadFrequently: true });
  context.imageSmoothingQuality = "high";
  const frames = new Uint8Array(total * size);
  let patience = 250;
  for (let n = 0; n < total; n++) {
    // The video can say that it's there a bit before it shows the new frame. A page out of sight doesn't show it, and a
    // browser may not when it's the same one, so it's only worth some time
    const shows = new Promise(resolve => video.requestVideoFrameCallback?.(() => resolve(true)) ?? resolve(true));
    await seek(start + n * step + .001);
    if (!video.error && !document.hidden) {
      const seen = await Promise.race([shows, new Promise(resolve => setTimeout(resolve, patience))]);
      patience = seen ? 250 : patience / 2;
    }
    if (stopped() || video.error) return null;
    context.clearRect(0, 0, width, height);
    context.drawImage(video, 0, 0, width, height);
    frames.set(context.getImageData(0, 0, width, height).data, n * size);
    say(`Reading the video: ${Math.round(100 * (n + 1) / total)}%`);
  }
  Object.assign(clip, { which, frames });
  return frames;
}


// --- The conversion ---

/** The options of sign_video(). */
function readOptions(clip) {
  const { palette, brightness, limit, ...options } = readFields();
  const { colors, black, start, duration, frame_ticks } = options;
  return {
    ...options,
    rows: sizeOf(clip).rows,
    colors: { color: colors, gray: null, white: ["FFFFFF"] }[palette],
    gamma: 2.2 * 2 ** (-brightness / 10),
    black: black / 100,
    start: clip.seconds ? start : 0,
    duration: clip.seconds ? Math.min(duration, clip.seconds - start) : null,
    frame_ticks: Number(frame_ticks),
    limit: limit * 1024,
  };
}

const PIXELS = 8e6;  // of all the frames. They take 2 GB of memory, and the game would hardly place more

const changed = converter({
  module: "video",
  reading: "Reading the file",
  open,
  show,

  summary(clip) {
    const { cols, rows, pixel } = sizeOf(clip);
    if (!cols) return "Choose a width";
    const [wide, tall] = [cols, rows].map((pixels, k) => Math.max(2, Math.ceil(pixels * pixel[k] + MARGIN)));
    $("blocks").textContent = `A TV of ${wide + 4} × ${tall + 2} blocks`;
    return `${cols} x ${rows} pixels`;
  },

  async convert(clip, ask, now) {
    const options = readOptions(clip), { cols, rows } = options;
    const frames = clip.seconds ? options.duration * 40 / options.frame_ticks : 1, pixels = frames * cols * rows;
    if (pixels > PIXELS) {
      return { problem: `That's too much: ${count(Math.round(frames), "frame")} of ${cols} x ${rows} pixels. Choose a shorter part, a smaller width or fewer frames per second.` };
    }
    let source = clip.bytes;
    if (!source) {
      // Twice as large if they aren't too many, for Python to make them smaller as it does with the pictures
      options.size = [cols, rows].map(side => side * (pixels < 4e6 ? 2 : 1));
      source = await readFrames(clip, options, ...options.size, now);
      if (now.stopped()) return;
      if (!source) {
        const last = Math.floor(video.currentTime * 10) / 10;
        await load(clip.url);
        return { problem: `The video is damaged or incomplete: it can't be read from ${number(last)} s on. Choose a part before that, or convert it again in another program.` };
      }
      now.say("Converting");
      options.start = 0;
      options.duration = null;
    }
    return ask("convert", ["/source", JSON.stringify(options), "/blueprint.json", "/look"],
      { write: { "/source": source }, read: { look: "/look" } });
  },

  result(clip, answer) {
    const { order, ticks, blocks, steady, packet, limit, signs } = answer;
    makeTV(clip, answer);
    view("tv");
    $("compare").hidden = false;
    const fields = readFields(), most = Math.min(limit, fields.limit * 1024), seconds = order.length * ticks / 40;
    const where = `a TV of ${blocks[0]} × ${blocks[1]} blocks`, moves = order.length > 1;
    const lines = [moves
      ? `It plays ${count(order.length, "frame")} at ${number(Math.round(400 / ticks) / 10)} per second, ${number(Math.round(seconds * 10) / 10)} s in all, on ${where}.`
      : `It shows the picture on ${where}.`];
    lines.push(packet <= limit
      ? `It has ${count(signs, "Digital Sign")} and ${kilobytes(packet)}. The game places blueprints of up to ${kilobytes(limit)}.`
      : `The game won't place it: it has ${kilobytes(packet)} and the limit is ${kilobytes(limit)}.`);
    if (packet > most || signs > fields.signs) {
      const over = [];
      if (packet <= limit && packet > most) over.push(`be as small as ${kilobytes(most)}`);
      if (signs > fields.signs) over.push(`have as few as ${count(fields.signs, "Digital Sign")}`);
      // How much each option has to change: tried on several videos, it's enough nearly always
      const [size, many] = [most / packet, fields.signs / signs].map(part => Math.min(1, .95 * part));
      const room = Math.min(size, many), width = Math.floor(fields.cols * Math.min(size ** .7, many ** 1.1));
      const other = [`a width of ${Math.max(8, width)} pixels`];
      if (moves) {
        const length = Math.floor(seconds * room ** 1.2 * 10) / 10, pictures = new Set(order).size / seconds;
        const rate = RATES.find(rate => rate <= pictures * room ** 1.6);
        if (length) other.push(`a length of ${length} s`);
        if (rate) other.push(`${Math.round(rate * 10) / 10} frames per second`);
      }
      lines.push(`${over.length ? `It can't ${over.join(", or ")}. ` : ""}Try with ${other.join(", or ")}.`);
    } else if (steady > .06) {
      const other = ["a smaller width"];
      if (moves) other.push("a shorter part", "fewer frames per second");
      if (signs / fields.signs > packet / most) other.push("more Digital Signs");
      lines.push((moves ? "To fit, it has fewer colors, and what barely changes stays still. " : "To fit, it has fewer colors. ") +
        `It will be sharper with ${other.join(", ").replace(/, (?=[^,]*$)/, " or ")}.`);
    }
    return lines;
  },

  restore() {
    $("compare").hidden = true;
    viewOriginal();
  },

  /** The picture in the middle, inside its frame. */
  icon(clip) {
    const side = 256, edge = 12, canvas = new OffscreenCanvas(side, side), context = canvas.getContext("2d");
    const { backdrop, bezel } = $("options").elements;
    context.fillStyle = bezel.value;
    context.fillRect(0, 0, side, side);
    context.fillStyle = backdrop.value;
    context.fillRect(edge, edge, side - 2 * edge, side - 2 * edge);
    const room = side - 2 * edge, scale = room / Math.max(clip.width, clip.height);
    const [width, height] = [clip.width * scale, clip.height * scale];
    context.imageSmoothingEnabled = false;
    context.drawImage($("tv"), (side - width) / 2, (side - height) / 2, width, height);
    return canvas;
  },

  sample: () => sampleFile("example.mp4", "Example.mp4"),
});

$("compare").onclick = () => $("tv").hidden ? view("tv") : viewOriginal();
$("pause").onclick = () => {
  paused = !paused;
  view($("view").dataset.shows);
};
// The original repeats the part that is chosen
video.ontimeupdate = () => {
  const { start, duration } = readFields();
  if (!video.paused && (video.currentTime < start - .1 || video.currentTime > start + duration)) video.currentTime = start;
};

/** Shows the options that make sense with the others. */
function showOptions() {
  const { palette, solid } = readFields();
  $("many").hidden = palette !== "color";
  $("options").elements.colors.disabled = palette !== "color";  // or a wrong number there would stop the conversion
  $("mix").hidden = solid;
}
$("options").addEventListener("change", showOptions);
addEventListener("pageshow", showOptions);  // the browser can fill them in again when one comes back to the page
