import type { FamilyStat } from "../api/types";

export function FamilyTable({ families }: { families: FamilyStat[] }) {
  if (families.length === 0) {
    return <p className="muted">数据集中没有可展示的任务族。</p>;
  }
  return (
    <table className="table family-table">
      <thead>
        <tr>
          <th>family</th>
          <th className="num">n</th>
          <th className="num">pass</th>
          <th>通过率</th>
        </tr>
      </thead>
      <tbody>
        {families.map((family) => {
          const rate = Math.round(family.pass_rate * 100);
          return (
            <tr key={family.family}>
              <td>
                <code>{family.family}</code>
              </td>
              <td className="num">{family.n}</td>
              <td className="num">{family.pass}</td>
              <td>
                <span className="rate-cell">
                  <span className="rate-track">
                    <span
                      className={`rate-fill ${rate === 100 ? "rate-full" : rate === 0 ? "rate-zero" : ""}`}
                      style={{ width: `${rate}%` }}
                    />
                  </span>
                  <span className="rate-value">{rate}%</span>
                </span>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
