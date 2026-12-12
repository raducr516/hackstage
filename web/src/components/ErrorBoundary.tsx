import { Component, type ReactNode } from "react";
import { AlertTriangle, RotateCcw } from "lucide-react";

interface Props {
  resetKey: string;
  children: ReactNode;
}

interface State {
  error: Error | null;
}

/**
 * Barieră de eroare pentru spațiile de lucru: o eroare neașteptată într-un ecran
 * nu lasă proiectorul gol și oferă recuperare pe loc fără repornirea serverului.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidUpdate(prevProps: Props): void {
    if (prevProps.resetKey !== this.props.resetKey && this.state.error) {
      this.setState({ error: null });
    }
  }

  handleRetry = () => {
    this.setState({ error: null });
  };

  render() {
    if (!this.state.error) return this.props.children;
    const msg = this.state.error.message || "Eroare necunoscută în interfață.";
    return (
      <main
        data-testid="error-boundary"
        className="flex min-h-0 flex-1 items-center justify-center bg-bg p-8"
      >
        <div className="flex w-full max-w-xl flex-col items-center gap-4 rounded-lg border border-bad/50 bg-panel p-8 text-center shadow-xl">
          <div className="flex size-12 items-center justify-center rounded-full bg-bad/15 text-bad">
            <AlertTriangle className="size-6" />
          </div>
          <h1 className="text-2xl font-extrabold text-ink">
            Ecranul a întâmpinat o eroare
          </h1>
          <p className="text-base leading-relaxed text-ink-soft">
            Datele serii și serverul rămân active. Poți reîncărca acest ecran sau poți trece la alt spațiu din bara de sus.
          </p>
          <p
            data-testid="error-boundary-message"
            className="w-full rounded border border-rule bg-bg px-3.5 py-2.5 text-left font-mono text-sm text-bad break-words"
          >
            {msg}
          </p>
          <div className="mt-1 flex flex-wrap items-center justify-center gap-3">
            <button
              type="button"
              data-testid="error-boundary-retry"
              onClick={this.handleRetry}
              className="flex items-center gap-2 rounded border border-accent/60 bg-accent/15 px-4 py-2 text-sm font-bold text-accent transition-colors hover:bg-accent/25"
            >
              <RotateCcw className="size-4" />
              <span>Reîncarcă ecranul</span>
            </button>
            <a
              href="/montaj"
              className="rounded border border-rule bg-panel-2 px-4 py-2 text-sm font-semibold text-ink hover:border-accent/60 hover:text-accent"
            >
              Înapoi la Montaj
            </a>
          </div>
        </div>
      </main>
    );
  }
}
