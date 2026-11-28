// Compila o frontend (React + JSX) com esbuild para frontend/dist.
// `node build.mjs --watch` recompila a cada alteração (útil para desenvolver).
import * as esbuild from "esbuild";
import { cpSync, mkdirSync, rmSync, watch as fsWatch } from "node:fs";

const watch = process.argv.includes("--watch");
rmSync("dist", { recursive: true, force: true });
mkdirSync("dist/assets", { recursive: true });
cpSync("index.html", "dist/index.html");
const copyCss = () => cpSync("src/styles.css", "dist/assets/styles.css");
copyCss();

const options = {
  entryPoints: ["src/main.jsx"],
  bundle: true,
  minify: !watch,
  sourcemap: watch,
  outfile: "dist/assets/app.js",
  jsx: "automatic",
  loader: { ".jsx": "jsx" },
  define: { "process.env.NODE_ENV": watch ? '"development"' : '"production"' },
  target: ["es2020"],
  logLevel: "info",
};

if (watch) {
  const ctx = await esbuild.context(options);
  await ctx.watch();
  fsWatch("src/styles.css", copyCss);
} else {
  await esbuild.build(options);
}
