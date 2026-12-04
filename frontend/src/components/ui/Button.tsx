import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { forwardRef, type ButtonHTMLAttributes } from "react";
import { cn } from "../../lib/utils";
import { Spinner } from "./Spinner";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-sm border font-medium transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brass-300/70 focus-visible:ring-offset-2 focus-visible:ring-offset-graphite-950 disabled:pointer-events-none disabled:opacity-45",
  {
    variants: {
      variant: {
        primary:
          "border-brass-400/60 bg-brass-300 text-graphite-950 hover:bg-brass-200 active:bg-brass-400",
        secondary:
          "border-graphite-600 bg-graphite-800 text-ivory-100 hover:border-graphite-500 hover:bg-graphite-750",
        outline:
          "border-graphite-600 bg-transparent text-ivory-200 hover:border-brass-500/50 hover:text-brass-100",
        ghost:
          "border-transparent bg-transparent text-ivory-300 hover:bg-graphite-800 hover:text-ivory-100",
        danger:
          "border-rust-400/50 bg-rust-500/15 text-rust-100 hover:border-rust-300/60 hover:bg-rust-500/25",
      },
      size: {
        xs: "h-7 px-2.5 text-2xs",
        sm: "h-8 px-3 text-xs",
        md: "h-9 px-4 text-sm",
        lg: "h-10 px-5 text-sm",
        icon: "h-8 w-8",
        "icon-sm": "h-7 w-7",
      },
    },
    defaultVariants: { variant: "secondary", size: "md" },
  },
);

export interface ButtonProps
  extends ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  asChild?: boolean;
  loading?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  (
    { className, variant, size, asChild = false, loading = false, disabled, children, ...props },
    ref,
  ) => {
    const Comp = asChild ? Slot : "button";
    return (
      <Comp
        ref={ref}
        className={cn(buttonVariants({ variant, size }), className)}
        disabled={disabled || loading}
        {...props}
      >
        {loading ? (
          <>
            <Spinner className="h-3.5 w-3.5" />
            {children}
          </>
        ) : (
          children
        )}
      </Comp>
    );
  },
);

Button.displayName = "Button";
