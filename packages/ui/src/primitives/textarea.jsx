import { cn } from "@cad/ui/utils"

/**
 * shadcn's textarea as shipped, as `input.jsx` is: on the viewer's type scale (`text-ui`), with no window breakpoint
 * (`docs/design-system.md`). It keeps its height (`rows`) and scrolls what is longer, rather than growing with it.
 */
function Textarea({
  className,
  ...props
}) {
  return (
    <textarea
      data-slot="textarea"
      className={cn(
        "flex w-full min-w-0 resize-none rounded-md border border-input bg-transparent px-3 py-2 text-ui shadow-xs transition-[color,box-shadow] outline-none placeholder:text-muted-foreground disabled:cursor-not-allowed disabled:opacity-50 dark:bg-input/30",
        "focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50",
        "aria-invalid:border-destructive aria-invalid:ring-destructive/20 dark:aria-invalid:ring-destructive/40",
        className
      )}
      {...props} />
  );
}

export { Textarea }
