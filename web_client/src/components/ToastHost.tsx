import { AnimatePresence, motion } from 'framer-motion';
import { AlertCircle, CheckCircle2, Info } from 'lucide-react';
import type { ToastItem } from '@/types';
import { cn } from '@/utils/format';

interface ToastHostProps {
  toasts: ToastItem[];
}

export function ToastHost({ toasts }: ToastHostProps) {
  return (
    <div className="fixed bottom-20 lg:bottom-6 right-4 lg:right-6 z-50 flex flex-col items-end gap-2 pointer-events-none">
      <AnimatePresence>
        {toasts.map((t) => (
          <motion.div
            key={t.id}
            initial={{ opacity: 0, y: 12, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 8, scale: 0.96 }}
            transition={{ duration: 0.18 }}
            className={cn(
              'pointer-events-auto flex items-center gap-2 rounded-xl bg-[#1C1C1E] border px-3.5 py-2.5 text-[12.5px] font-medium text-white shadow-xl',
              t.tone === 'success' && 'border-[#30D158]/35',
              t.tone === 'danger' && 'border-[#FF453A]/35',
              t.tone === 'neutral' && 'border-white/[0.12]',
            )}
          >
            {t.tone === 'success' && (
              <CheckCircle2 className="h-4 w-4 text-[#30D158] shrink-0" strokeWidth={1.75} />
            )}
            {t.tone === 'danger' && (
              <AlertCircle className="h-4 w-4 text-[#FF453A] shrink-0" strokeWidth={1.75} />
            )}
            {t.tone === 'neutral' && (
              <Info className="h-4 w-4 text-[#0A84FF] shrink-0" strokeWidth={1.75} />
            )}
            <span>{t.message}</span>
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  );
}
