import { ADVISOR_FIELDS, ADVISOR_MAX_LENGTH, type Advisor } from '../utils/advisor';
import { INPUT, PANEL, PANEL_TITLE } from './styles';

interface AdvisorFormProps {
  advisor: Advisor;
  isSaved: boolean;
  onChange: (advisor: Advisor) => void;
}

/** The advisor's contact details, printed at the foot of every brief. */
export function AdvisorForm({ advisor, isSaved, onChange }: AdvisorFormProps) {
  const filled = ADVISOR_FIELDS.filter(({ key }) => advisor[key].trim()).length;
  return (
    <details className={PANEL}>
      <summary className={PANEL_TITLE}>
        Your details for every brief
        <span className="block text-base font-normal">
          {filled === 0 ? 'Not filled in' : `${filled} of ${ADVISOR_FIELDS.length} filled in`}
        </span>
      </summary>
      <fieldset>
        <legend className="sr-only">Your details for every brief</legend>
        <p className="mt-2 leading-snug">Optional. Empty fields are left off.</p>
        {ADVISOR_FIELDS.map(({ key, label, type, autoComplete }) => (
          <label key={key} className="mt-2 block font-semibold">
            {label}
            <input
              type={type}
              autoComplete={autoComplete}
              maxLength={ADVISOR_MAX_LENGTH}
              value={advisor[key]}
              onChange={(event) => onChange({ ...advisor, [key]: event.target.value })}
              className={INPUT}
            />
          </label>
        ))}
        <p role="status" className="mt-2 empty:mt-0">
          {isSaved ? '' : 'This browser would not save these details. They last until you reload.'}
        </p>
      </fieldset>
    </details>
  );
}
