import { Group, Panel, Separator } from "react-resizable-panels";
import { SourcesPanel } from "./Sources";
import { ProgramPanel } from "./Program";
import { MomentsPanel } from "./MomentsPanel";
import { WhyPanel } from "./WhyTable";
import { ClipListPanel } from "./ClipList";
import { TimelinePanel } from "./timeline/Timeline";

function Handle({ dir }: { dir: "x" | "y" }) {
  return (
    <Separator className={dir === "x"
      ? "w-1.5 shrink-0 border-x border-rule/70 bg-bg transition-colors hover:bg-accent/60 data-[separator=active]:bg-accent"
      : "h-1.5 shrink-0 border-y border-rule/70 bg-bg transition-colors hover:bg-accent/60 data-[separator=active]:bg-accent"} />
  );
}

/** Spațiul Montaj (B1–B5): surse | program | faze, de ce așa și clipuri, cronologia jos. */
export function Montaj() {
  return (
    <main data-testid="space-Montaj" className="min-h-0 flex-1">
      <Group orientation="vertical" id="montaj-v" className="h-full">
        <Panel id="top" defaultSize="72%" minSize="40%">
          <Group orientation="horizontal" id="montaj-h" className="h-full">
            <Panel id="sources" defaultSize="23%" minSize={280}><SourcesPanel /></Panel>
            <Handle dir="x" />
            <Panel id="program" defaultSize="38%" minSize={560}><ProgramPanel /></Panel>
            <Handle dir="x" />
            <Panel id="right" defaultSize="39%" minSize={420}>
              <Group orientation="vertical" id="montaj-right" className="h-full">
                <Panel id="moments" defaultSize="42%" minSize={180}><MomentsPanel /></Panel>
                <Handle dir="y" />
                <Panel id="why" defaultSize="33%" minSize={120}><WhyPanel /></Panel>
                <Handle dir="y" />
                <Panel id="clips" defaultSize="25%" minSize={120}><ClipListPanel /></Panel>
              </Group>
            </Panel>
          </Group>
        </Panel>
        <Handle dir="y" />
        <Panel id="timeline" defaultSize="28%" minSize={180}>
          <TimelinePanel />
        </Panel>
      </Group>
    </main>
  );
}
