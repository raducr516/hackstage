import { useEffect } from "react";
import { Navigate, Outlet, Route, Routes } from "react-router-dom";
import { LinkBanner, TopBar } from "@/components/TopBar";
import { Livrare } from "@/pages/Livrare";
import { Setari } from "@/pages/Setari";
import { Phone } from "@/pages/Phone";
import { Detectare } from "@/pages/detectare/Detectare";
import { Subtitrari } from "@/pages/Subtitrari";
import { Cifre } from "@/pages/Cifre";
import { Perete } from "@/pages/perete/Perete";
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
        <Route path="/detectare" element={<Detectare />} />
        <Route path="/subtitrari" element={<Subtitrari />} />
        <Route path="/livrare" element={<Livrare />} />
        <Route path="/setari" element={<Setari />} />
        <Route path="/cifre" element={<Cifre />} />
        <Route path="/perete" element={<Perete />} />
      </Route>
      <Route path="/telefon" element={<Phone />} />
      <Route path="*" element={<Navigate to="/montaj" replace />} />
    </Routes>
  );
}
