# Greffier: interfața

Vite, React, TypeScript, Tailwind 4, componente în stil shadcn/ui (`components.json`), zustand, lucide, hls.js, fontul Archivo pus local (`@fontsource-variable/archivo`, OFL).

## Pornire

```bash
./run                      # serverul lui A în mod exemplu, pe 8701 (din rădăcina repo-ului)
npm --prefix web install --prefer-offline
npm --prefix web run dev   # http://localhost:5173
```

Adresa serverului: `VITE_GREFFIER_URL` (vezi `.env.example`), implicit `http://127.0.0.1:8701`. Pe hotspot: `VITE_GREFFIER_URL=http://<ip-cristi>:8701 npm --prefix web run dev`.

## Structura

- `src/lib/contract.ts`: tipurile din `CONTRACT.md` (0.3.0)
- `src/store/state.ts`: depozitul unic; `hello` dă starea întreagă, evenimentele de pe `/ws` o actualizează
- `src/lib/live.ts`: legătura WebSocket, cu reconectare
- `src/components/TopBar.tsx`: bara de sus
- `src/pages/`: spațiile Montaj, Detectare, Subtitrări, Livrare (goale în B0) și pagina Telefon
