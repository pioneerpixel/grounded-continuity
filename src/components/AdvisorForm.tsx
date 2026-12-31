import { ADVISOR_FIELDS, ADVISOR_MAX_LENGTH, type Advisor } from '../utils/advisor';

interface AdvisorFormProps {
  advisor: Advisor;
  isSaved: boolean;
  onChange: (advisor: Advisor) => void;
}

/** The advisor's contact details, printed at the foot of every brief. */
export function AdvisorForm({ advisor, isSaved, onChange }: AdvisorFormProps) {
  return (
    <fieldset>
      <legend className="text-lg font-bold">Your details for every brief</legend>
      <p className="mt-1 leading-snug">Optional. Empty fields are left off.</p>
      {ADVISOR_FIELDS.map(({ key, label, type, autoComplete }) => (
        <label key={key} className="mt-2 block font-semibold">
          {label}
          <input
            type={type}
            autoComplete={autoComplete}
            maxLength={ADVISOR_MAX_LENGTH}
            value={advisor[key]}
            onChange={(event) => onChange({ ...advisor, [key]: event.target.value })}
            className="mt-1 block w-full rounded border border-control bg-white px-3 py-2 font-normal"
          />
        </label>
      ))}
      <p role="status" className="mt-2 empty:mt-0">
        {isSaved ? '' : 'This browser would not save these details. They last until you reload.'}
      </p>
    </fieldset>
  );
}
