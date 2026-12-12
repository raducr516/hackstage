import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import "./index.css";
import "./studio.css";
import "./workspaces.css";
import App from "./App";

// Păstrează asocierea cu telefonul și harta serii după schimbarea numelui.
try {
  for (const [storage, suffix] of [
    [localStorage, "phone.code"],
    [localStorage, "phone.origin"],
    [sessionStorage, "cifre.replayed"],
  ] as const) {
    const oldKey = "grefier." + suffix;
    const value = storage.getItem(oldKey);
    if (value !== null && storage.getItem("greffier." + suffix) === null) {
      storage.setItem("greffier." + suffix, value);
      storage.removeItem(oldKey);
    }
  }
} catch {
  // Codul de telefon funcționează și când browserul blochează stocarea.
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
