// Runs Python in a thread of its own, so the page keeps answering while it converts. Its address says which of the
// modules of web/python it runs.
//
// shared.js sends {id, call, args, write, read}: the function to call, the files to write before, {path: bytes}, and the
// ones to read after, {name: path}. It gets back {id, ...answer}: what the function answers, with those files and, if
// something can't be done, `problem` with the reason. Without an id come {loaded}, whether Python could be loaded, and
// {tell}, what to show on the screen while a function works.

const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
const MIDO = "https://files.pythonhosted.org/packages/fd/28/45deb15c11859d2f10702b32e71de9328a9fa494f989626916db39a9617f/" +
  "mido-1.3.3-py3-none-any.whl";
const PACKAGES = { midi: ["numpy", "packaging", MIDO], video: ["numpy", "pillow"] };

const { searchParams } = new URL(import.meta.url);
let python, converter;

async function load() {
  const name = searchParams.get("module");
  const code = fetch(new URL(`python.zip?v=${searchParams.get("v")}`, import.meta.url));
  const { loadPyodide } = await import(PYODIDE + "pyodide.mjs");
  python = await loadPyodide({ indexURL: PYODIDE, packages: PACKAGES[name] });
  const response = await code;
  if (!response.ok) throw new Error(`python.zip: ${response.status}`);
  python.unpackArchive(await response.arrayBuffer(), "zip", { extractDir: "/page" });
  python.registerJsModule("screen", { tell: text => postMessage({ tell: text }) });
  python.runPython("import sys; sys.path.insert(0, '/page')");
  converter = python.pyimport(name);
}

const loading = load();
loading.then(() => postMessage({ loaded: true }), error => postMessage({ loaded: false, log: String(error) }));

self.onmessage = async ({ data: { id, call, args, write = {}, read = {} } }) => {
  try {
    await loading;
    for (const [path, bytes] of Object.entries(write)) python.FS.writeFile(path, bytes);
    const answer = JSON.parse(converter[call](...args));
    if (!answer.problem) {
      for (const [name, path] of Object.entries(read)) answer[name] = python.FS.readFile(path);
    }
    postMessage({ id, ...answer });
  } catch (error) {
    postMessage({ id, problem: "The converter stopped working. Reload the page and try again.", log: String(error) });
  }
};
