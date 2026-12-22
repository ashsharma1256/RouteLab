// Include upstream license texts with each static build. No packages are fetched.
import { readFileSync, readdirSync, writeFileSync } from "node:fs";
const packages = [
  "@fontsource-variable/inter",
  "@fontsource-variable/manrope",
  "katex",
  "leaflet",
  "lucide-react",
  "react",
  "react-dom",
  "react-leaflet",
  "@react-leaflet/core",
  "scheduler",
  "tailwindcss",
];
const notices = packages.map((name) => {
  const dir = "node_modules/" + name;
  const file = readdirSync(dir).find((s) => /^license(\.md|\.txt)?$/i.test(s));
  if (!file) throw Error("Missing license for " + name);
  const { version } = JSON.parse(readFileSync(dir + "/package.json", "utf8"));
  return name + " " + version + "\n\n" + readFileSync(dir + "/" + file, "utf8");
});
writeFileSync("dist/THIRD-PARTY-NOTICES.txt", notices.join("\n\n"));
