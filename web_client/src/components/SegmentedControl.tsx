import { motion } from 'framer-motion';
import { cn } from '@/utils/format';

export interface SegmentedOption<T extends string> {
  value: T;
  label: string;
  activeBg?: string;
  activeText?: string;
}

interface SegmentedControlProps<T extends string> {
  options: SegmentedOption<T>[];
  value: T;
  onChange: (value: T) => void;
  layoutId: string;
  size?: 'sm' | 'md';
  className?: string;
  disabled?: boolean;
}

export function SegmentedControl<T extends string>({
  options,
  value,
  onChange,
  layoutId,
  size = 'md',
  className,
  disabled = false,
}: SegmentedControlProps<T>) {
  return (
    <div
      role="radiogroup"
      className={cn(
        'relative inline-grid rounded-[10px] bg-[#141416] p-[3px] border border-white/[0.08]',
        disabled && 'opacity-50 pointer-events-none',
        className,
      )}
      style={{ gridTemplateColumns: `repeat(${options.length}, minmax(0, 1fr))` }}
    >
      {options.map((opt) => {
        const isActive = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            role="radio"
            aria-checked={isActive}
            onClick={() => onChange(opt.value)}
            className={cn(
              'relative z-10 flex items-center justify-center rounded-[7px] font-medium transition-colors duration-150 select-none whitespace-nowrap',
              size === 'sm' ? 'h-7 px-2 text-[11.5px]' : 'h-8 px-2.5 text-[12px]',
              isActive
                ? opt.activeText ?? 'text-white'
                : 'text-[rgba(235,235,245,0.56)] hover:text-white',
            )}
          >
            {isActive && (
              <motion.span
                layoutId={layoutId}
                transition={{ type: 'spring', stiffness: 480, damping: 38 }}
                className={cn(
                  'absolute inset-0 -z-10 rounded-[7px] border border-white/[0.08]',
                  opt.activeBg ?? 'bg-[#2C2C2E]',
                )}
              />
            )}
            <span>{opt.label}</span>
          </button>
        );
      })}
    </div>
  );
}
