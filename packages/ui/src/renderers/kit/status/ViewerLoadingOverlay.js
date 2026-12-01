import LoadingIndicator from "./LoadingIndicator.js";

/**
 * A view's loading: the cover over the view's area (the frame's stage), and the step centred on it, as the strip and the
 * alert card are: no panel moves it.
 */
export default function ViewerLoadingOverlay({ loading, operationKey }) {
  if (!loading?.opening) return null;
  return (
    <div className="pointer-events-none absolute inset-0 z-20">
      <div className="cad-loading-overlay absolute inset-0" />
      <div className="absolute inset-0 flex items-center justify-center px-4 text-popover-foreground" data-loading-centre="">
        <LoadingIndicator progress={loading.progress} operationKey={operationKey} />
      </div>
    </div>
  );
}
