// Runs Python in a thread of its own, so the page keeps answering while a song is converted.
//
// page.js sends {id, action, ...input} and gets back {id, ...answer}: what converter.py answers and, if something can't
// be done, `problem` with the reason. Before that, a message without id tells whether the converter could be loaded.

const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
const MIDO = "https://files.pythonhosted.org/packages/fd/28/45deb15c11859d2f10702b32e71de9328a9fa494f989626916db39a9617f/" +
  "mido-1.3.3-py3-none-any.whl";

let python, converter;

async function load() {
  const code = fetch(new URL("python.zip" + new URL(import.meta.url).search, import.meta.url));
  const { loadPyodide } = await import(PYODIDE + "pyodide.mjs");
  python = await loadPyodide({ indexURL: PYODIDE, packages: ["numpy", "packaging", MIDO] });
  const response = await code;
  if (!response.ok) throw new Error(`python.zip: ${response.status}`);
  python.unpackArchive(await response.arrayBuffer(), "zip", { extractDir: "/page" });
  python.runPython("import sys; sys.path.insert(0, '/page')");
  converter = python.pyimport("converter");
}

const actions = {
  open({ midi }) {
    python.FS.writeFile("/song.mid", midi);
    return JSON.parse(converter.open_song("/song.mid"));
  },

  convert({ options }) {
    return JSON.parse(converter.convert("/song.mid", JSON.stringify(options), "/blueprint.json"));
  },

  pack({ name, icon }) {
    python.FS.writeFile("/icon.png", icon);
    const answer = JSON.parse(converter.pack("/blueprint.json", name, "/icon.png", "/song.zip"));
    return { ...answer, zip: python.FS.readFile("/song.zip") };
  },
};

const loading = load();
loading.then(() => postMessage({ loaded: true }), error => postMessage({ loaded: false, log: String(error) }));

self.onmessage = async ({ data: { id, action, ...input } }) => {
  try {
    await loading;
    postMessage({ id, ...actions[action](input) });
  } catch (error) {
    postMessage({ id, problem: "The converter stopped working. Reload the page and try again.", log: String(error) });
  }
};
