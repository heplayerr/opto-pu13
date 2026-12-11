interface PnppkLogoProps {
  className?: string;
}

/**
 * Геометрический знак ПАО «ПНППК» (как на pnppk.ru):
 * треугольник-стрелка курса слева и три дуговых сегмента компасного кольца справа.
 */
export function PnppkLogo({ className = 'h-7 w-auto' }: PnppkLogoProps) {
  return (
    <svg
      viewBox="0 0 120 96"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-label="Логотип ПАО ПНППК"
    >
      {/* Остроконечный треугольник-стрелка вверх, соосен с левым сегментом кольца */}
      <polygon points="35,2 7,46 63,46" fill="currentColor" />

      {/* Верхняя правая дуга кольца (12..3 часа) */}
      <path
        d="M 73 2 A 44 44 0 0 1 116 44 L 94 44 A 22 22 0 0 0 73 24 Z"
        fill="currentColor"
      />

      {/* Нижняя правая дуга кольца (3..6 часов) */}
      <path
        d="M 116 50 A 44 44 0 0 1 73 94 L 73 72 A 22 22 0 0 0 94 50 Z"
        fill="currentColor"
      />

      {/* Нижняя левая дуга кольца (6..9 часов) */}
      <path
        d="M 67 94 A 44 44 0 0 1 24 50 L 46 50 A 22 22 0 0 0 67 72 Z"
        fill="currentColor"
      />
    </svg>
  );
}
