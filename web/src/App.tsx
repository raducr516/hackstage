import { useEffect } from "react";
import { Navigate, Outlet, Route, Routes } from "react-router-dom";
import { LinkBanner, TopBar } from "@/components/TopBar";
import { EmptySpace } from "@/pages/Empty";
import { Phone } from "@/pages/Phone";
import { Subtitrari } from "@/pages/Subtitrari";
import { Montaj } from "@/pages/montaj/Montaj";
import { connect } from "@/lib/live";

function Workspace() {
  useEffect(() => connect(), []);
  return (
    <div className="flex h-full flex-col">
      <TopBar />
      <LinkBanner />
      <Outlet />
    </div>
  );
}

export default function App() {
  return (
    <Routes>
      <Route element={<Workspace />}>
        <Route path="/montaj" element={<Montaj />} />
        <Route
          path="/detectare"
          element={
            <EmptySpace
              title="Detectare"
              description="Semnalele ultimelor minute, curba de potențial și jurnalul serii cu explicația fiecărui vârf."
            />
          }
        />
        <Route path="/subtitrari" element={<Subtitrari />} />
        <Route
          path="/livrare"
          element={
            <EmptySpace
              title="Livrare"
              description="Coada de clipuri pe stări, etichetele de drepturi, pachetul serii și legătura pentru telefon."
            />
          }
        />
      </Route>
      <Route path="/telefon" element={<Phone />} />
      <Route path="*" element={<Navigate to="/montaj" replace />} />
    </Routes>
  );
}
