import { forwardRef, type ButtonHTMLAttributes } from "react";
import { Spinner } from "./Spinner";

type Variant = "primary" | "secondary" | "ghost" | "danger" | "subtle";
type Size = "sm" | "md" | "lg";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
  loading?: boolean;
  fullWidth?: boolean;
}

const variantClasses: Record<Variant, string> = {
  primary: "border border-transparent bg-light-primary text-light-on-primary shadow-sm hover:bg-light-primary-container",
  secondary: "border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface shadow-sm hover:bg-light-surface-container-low",
  ghost: "border border-transparent bg-transparent text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface",
  danger: "border border-transparent bg-light-error text-light-on-error shadow-sm hover:opacity-90",
  subtle: "border border-light-outline-variant bg-light-secondary-container text-light-on-secondary-container hover:opacity-90",
};

const sizeClasses: Record<Size, string> = {
  sm: "h-8 gap-1.5 px-3.5 text-xs",
  md: "h-10 gap-2 px-4 text-sm",
  lg: "h-11 gap-2 px-5 text-sm",
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "primary", size = "md", loading = false, fullWidth = false, className = "", children, disabled, type = "button", ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      disabled={disabled || loading}
      className={`inline-flex items-center justify-center whitespace-nowrap rounded-full font-semibold transition-colors duration-state-change ease-state-change disabled:cursor-not-allowed disabled:opacity-60 ${variantClasses[variant]} ${sizeClasses[size]} ${fullWidth ? "w-full" : ""} ${className}`}
      {...rest}
    >
      {loading && <Spinner className="h-4 w-4" />}
      {children}
    </button>
  );
});
