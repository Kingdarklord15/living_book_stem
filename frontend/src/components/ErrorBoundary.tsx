import { Component, type ErrorInfo, type ReactNode } from 'react';
import { AlertTriangle } from 'lucide-react';

interface Props {
  children: ReactNode;
  /** Shown in the message so the user knows which part of the app failed. */
  area: string;
}

interface State {
  error: Error | null;
}

/**
 * Without a boundary, one bad value from the API tears down the whole React tree and the window
 * goes blank with the failure only visible in the console. (This is what a Research Mode answer
 * containing an object where a string was expected used to do.) The boundary keeps the failure
 * local and tells the user what happened.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('[living-book] render failed', error, info.componentStack);
  }

  reset = () => this.setState({ error: null });

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="max-w-3xl mx-auto px-5 py-10">
        <div
          role="alert"
          className="p-5 rounded-2xl bg-red-500/10 border border-red-500/30 space-y-3 text-red-700 dark:text-red-300"
        >
          <div className="flex items-center gap-2 font-semibold text-sm">
            <AlertTriangle className="w-4 h-4" />
            {this.props.area} could not be displayed
          </div>
          <p className="text-xs leading-relaxed">
            The data came back from the server but could not be rendered. The full error is in the
            browser console.
          </p>
          <pre className="text-[11px] whitespace-pre-wrap opacity-80">{this.state.error.message}</pre>
          <button
            type="button"
            onClick={this.reset}
            className="px-3 py-1.5 rounded-lg text-xs font-semibold border border-red-500/40"
          >
            Try again
          </button>
        </div>
      </div>
    );
  }
}
