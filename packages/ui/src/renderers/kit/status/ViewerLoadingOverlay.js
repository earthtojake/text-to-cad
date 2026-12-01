import LoadingIndicator from "./LoadingIndicator.js";
import { VIEW_CENTRE_SHIFT_STYLE } from "../shell/viewportLayout.js";

/**
 * A view's loading: the cover over the picture (the model's area, which is the picture's), and the step on it centred on
 * the WHOLE view, as the strip and the alert card are (`VIEW_CENTRE_SHIFT_STYLE`): only the model moves with a panel.
 */
export default function ViewerLoadingOverlay({ loading, operationKey }) {
  if (!loading?.opening) return null;
  return (
    <div className="pointer-events-none absolute inset-0 z-20">
      <div className="cad-loading-overlay absolute inset-0" />
      <div className="absolute inset-0 flex items-center justify-center px-4 text-popover-foreground" style={VIEW_CENTRE_SHIFT_STYLE} data-loading-centre="">
        <LoadingIndicator progress={loading.progress} operationKey={operationKey} />
      </div>
    </div>
  );
}
