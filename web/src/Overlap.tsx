import type { Analysis } from './api'
import { percent } from './format'

/** One hue, light to dark; ink flips where the fill gets dark enough for white. */
const STEPS = ['#cce3fd', '#b6d5f8', '#9dc8f7', '#84b9f3', '#6aabf1', '#519ced', '#338ced', '#2370cd', '#1757ac', '#0e3d7e']

export function Overlap({ overlap }: { overlap: Analysis['overlap'] }) {
  if (overlap.funds.length < 2) return <p className="empty">Add at least two equity funds to see how much they overlap.</p>
  return (
    <div className="scroll">
      <table className="overlap">
        <thead>
          <tr>
            <td />
            {overlap.funds.map((f) => <th key={f} scope="col">{f}</th>)}
          </tr>
        </thead>
        <tbody>
          {overlap.matrix.map((row, i) => (
            <tr key={overlap.funds[i]}>
              <th scope="row">{overlap.funds[i]}</th>
              {row.map((value, j) => {
                if (i === j) return <td key={j} className="self">–</td>
                const step = Math.min(Math.floor(value * STEPS.length), STEPS.length - 1)
                return (
                  <td key={j} style={{ background: STEPS[step], color: step > 6 ? '#fff' : '#191919' }}
                    title={`${overlap.funds[i]} and ${overlap.funds[j]}: ${percent(value)} in common`}>
                    {percent(value, 0)}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
