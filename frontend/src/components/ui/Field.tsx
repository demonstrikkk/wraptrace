import {
  forwardRef,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";
import { cn } from "../../lib/utils";

const controlClasses =
  "w-full rounded-sm border border-graphite-600 bg-graphite-950/70 px-3 text-sm text-ivory-100 placeholder:text-ivory-600 transition-colors focus:border-brass-500/60 focus:outline-none focus:ring-1 focus:ring-brass-400/30 disabled:cursor-not-allowed disabled:opacity-50";

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(
  ({ className, ...props }, ref) => (
    <input ref={ref} className={cn(controlClasses, "h-9", className)} {...props} />
  ),
);
Input.displayName = "Input";

export const Textarea = forwardRef<
  HTMLTextAreaElement,
  TextareaHTMLAttributes<HTMLTextAreaElement>
>(({ className, ...props }, ref) => (
  <textarea
    ref={ref}
    className={cn(controlClasses, "min-h-28 resize-y py-2.5 leading-relaxed", className)}
    {...props}
  />
));
Textarea.displayName = "Textarea";

export const Select = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement>>(
  ({ className, children, ...props }, ref) => (
    <select
      ref={ref}
      className={cn(controlClasses, "h-9 appearance-none pr-8", className)}
      {...props}
    >
      {children}
    </select>
  ),
);
Select.displayName = "Select";

export function Label({
  htmlFor,
  children,
  required,
  hint,
  className,
}: {
  htmlFor?: string;
  children: ReactNode;
  required?: boolean;
  hint?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("mb-1.5 flex items-baseline justify-between gap-3", className)}>
      <label htmlFor={htmlFor} className="text-xs font-medium text-ivory-200">
        {children}
        {required ? <span className="ml-0.5 text-brass-300">*</span> : null}
      </label>
      {hint ? <span className="text-2xs text-ivory-600">{hint}</span> : null}
    </div>
  );
}

export function Field({
  label,
  htmlFor,
  required,
  hint,
  description,
  error,
  children,
  className,
}: {
  label?: ReactNode;
  htmlFor?: string;
  required?: boolean;
  hint?: ReactNode;
  description?: ReactNode;
  error?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={className}>
      {label ? (
        <Label htmlFor={htmlFor} required={required} hint={hint}>
          {label}
        </Label>
      ) : null}
      {children}
      {description && !error ? (
        <p className="mt-1.5 text-2xs leading-relaxed text-ivory-600">{description}</p>
      ) : null}
      {error ? <p className="mt-1.5 text-2xs text-rust-200">{error}</p> : null}
    </div>
  );
}
