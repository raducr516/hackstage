import { Group, Panel, Separator } from "react-resizable-panels";
import { SourcesPanel } from "./Sources";
import { ProgramPanel } from "./Program";
import { WhyPanel } from "./WhyTable";
import { ClipListPanel } from "./ClipList";
import { PanelFrame } from "@/components/PanelFrame";

function Handle({ dir }: { dir: "x" | "y" }) {
  return (
    <Separator className={dir === "x"
      ? "w-1.5 shrink-0 border-x border-rule/70 bg-bg transition-colors hover:bg-accent/60 data-[separator=active]:bg-accent"
      : "h-1.5 shrink-0 border-y border-rule/70 bg-bg transition-colors hover:bg-accent/60 data-[separator=active]:bg-accent"} />
  );
}

/** Spațiul Montaj (B1): surse | program | de ce așa și clipuri, cronologia jos. */
export function Montaj() {
  return (
    <main data-testid="space-Montaj" className="min-h-0 flex-1">
      <Group orientation="vertical" id="montaj-v" className="h-full">
        <Panel id="top" defaultSize="86%" minSize="40%">
          <Group orientation="horizontal" id="montaj-h" className="h-full">
            <Panel id="sources" defaultSize="23%" minSize={280}><SourcesPanel /></Panel>
            <Handle dir="x" />
            <Panel id="program" defaultSize="40%" minSize={560}><ProgramPanel /></Panel>
            <Handle dir="x" />
            <Panel id="right" defaultSize="37%" minSize={360}>
              <Group orientation="vertical" id="montaj-right" className="h-full">
                <Panel id="why" defaultSize="66%" minSize={140}><WhyPanel /></Panel>
                <Handle dir="y" />
                <Panel id="clips" defaultSize="34%" minSize={120}><ClipListPanel /></Panel>
              </Group>
            </Panel>
          </Group>
        </Panel>
        <Handle dir="y" />
        <Panel id="timeline" defaultSize="14%" minSize={80}>
          <PanelFrame testId="panel-timeline" title="Cronologie">
            <div className="flex h-full items-center justify-center text-ink-muted">Nimic în cronologie încă.</div>
          </PanelFrame>
        </Panel>
      </Group>
    </main>
  );
}
