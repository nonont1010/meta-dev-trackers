import { marked } from "./marked.esm.js";
import DOMPurify from "./purify.es.mjs";

const body = document.querySelector("#md-body");
const title = document.querySelector("#md-title");
const download = document.querySelector("#md-download");
const raw = document.querySelector("#md-raw");

const REPO = "nonont1010/meta-dev-trackers";
const BRANCH = "main";

function allowed(path) {
  return path.endsWith(".md") && !path.includes("..") && !path.startsWith("/");
}

function setLinks(path) {
  download.href = path;
  download.setAttribute("download", path.split("/").pop());
  raw.href = `https://raw.githubusercontent.com/${REPO}/${BRANCH}/docs/${path}`;
}

async function show(path) {
  if (!allowed(path)) {
    body.textContent = "That document path is not available.";
    return;
  }
  title.textContent = path;
  setLinks(path);
  const response = await fetch(path);
  if (!response.ok) {
    body.textContent = `Could not load ${path}.`;
    return;
  }
  const html = DOMPurify.sanitize(marked.parse(await response.text(), { gfm: true }));
  body.innerHTML = html;
  for (const link of body.querySelectorAll("a[href]")) {
    const href = link.getAttribute("href");
    if (!href || href.startsWith("http://") || href.startsWith("https://") || href.startsWith("#")) {
      if (href && (href.startsWith("http://") || href.startsWith("https://"))) {
        link.setAttribute("rel", "noreferrer");
        link.setAttribute("target", "_blank");
      }
      continue;
    }
    const next = new URL(href, new URL(path, window.location.href)).pathname;
    const docsRoot = window.location.pathname.replace(/\/[^/]*$/, "/");
    const rel = next.startsWith(docsRoot) ? next.slice(docsRoot.length) : href;
    if (rel.endsWith(".md") && allowed(rel)) {
      link.setAttribute("href", `?doc=${encodeURIComponent(rel)}`);
    }
  }
  const url = new URL(window.location.href);
  url.searchParams.set("doc", path);
  history.replaceState(null, "", url);
}

document.querySelectorAll("[data-md]").forEach((node) => {
  node.addEventListener("click", (event) => {
    event.preventDefault();
    show(node.getAttribute("data-md"));
    document.querySelector("#md-viewer").scrollIntoView({ behavior: "smooth", block: "start" });
  });
});

const initial = new URL(window.location.href).searchParams.get("doc") || "purpose.md";
show(initial);
