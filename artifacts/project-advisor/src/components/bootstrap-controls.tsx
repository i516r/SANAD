import { forwardRef, type ButtonHTMLAttributes, type TextareaHTMLAttributes } from 'react';

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'default' | 'destructive' | 'outline' | 'secondary' | 'ghost' | 'link';
  size?: 'default' | 'sm' | 'lg' | 'icon';
};

/**
 * واجهة ربط مع Bootstrap تحافظ على دلالات الأنواع والأحجام الخاصة بالتطبيق.
 * تمرير ref ضروري لأن Framer Motion يغلّف عناصر التحكم ويحتاج عنصر الزر
 * الفعلي لإدارة الحركة وإمكانية الوصول.
 */
export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className = '', variant = 'default', size = 'default', ...props }, ref) => {
    const variantClass = {
      default: 'btn-primary', destructive: 'btn-danger', outline: 'btn-outline-danger',
      secondary: 'btn-secondary', ghost: 'btn-link', link: 'btn-link',
    }[variant];
    return <button ref={ref} className={`btn ${variantClass} ${size === 'default' ? '' : `btn-${size}`} ${className}`.trim()} {...props} />;
  },
);
Button.displayName = 'Button';

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(
  // الاحتفاظ بخصائص textarea ومرجعه الأصليين مع إضافة فئة Bootstrap الأساسية
  // التي يستخدمها محرر الرسائل والنماذج الأخرى.
  ({ className = '', ...props }, ref) => <textarea ref={ref} className={`form-control ${className}`.trim()} {...props} />,
);
Textarea.displayName = 'Textarea';