import { ArrowDown } from 'lucide-react';
import { buttonClass } from './styles';

/** On narrow screens the results sit below the forms, so offer a way there. */
export function SeeResults() {
  return (
    <a href="#results" className={`${buttonClass('secondary', 'small')} lg:hidden`}>
      <ArrowDown aria-hidden size={16} /> See results
    </a>
  );
}
