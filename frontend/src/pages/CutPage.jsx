import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../api';
import { ChoiceNotes, MaterialCard } from '../components/AssemblyCards';
import { Layout } from '../components/Layout';
import { Messages } from '../components/Messages';
import { Table } from '../components/Table';
import { STATUS_LABELS } from '../labels';
import { useAction, useList, useQuickLengths } from '../hooks';
import { materialTitle } from '../assemblyDeck';
import {
  allLinesValid,
  hasChoice,
  markMissing,
  planRequest,
  planSignature,
  removeLine,
  replaceItem,
  resetChoice,
  restoreItem,
  totals,
  unplacedOf,
  updateLine,
  withOptions,
} from '../assemblyDraft';
import { addRecent, describePieces, loadRecent, makeEntry, saveRecent } from '../recentCuts';
import { addStockPieces, batchRequest, cutErrorText, cutsCount, fromRecent, stockDraft, toRecentPieces } from '../stockCut';

const mm = (value) => `${value.toLocaleString('ru-RU')} мм`;

/**
 * Резка на склад: нарезать куски впрок, все они идут на склад с новыми
 * номерами. Резка для изделия — в «Сборке», у неё есть заказчик. Куски
 * вводятся и заготовки подбираются той же карточкой материала, что и в сборке
 * (MaterialCard): раскрой считает сервер (POST /assemblies/plan), работник
 * может отметить «Нет на месте» или взять другую заготовку. Все резки
 * сохраняются одной операцией (POST /cuts/batch), ненайденные заготовки
 * пишутся в журнал.
 */
export const CutPage = () => {
  const [params] = useSearchParams();
  // "Резать" on the stock page passes the pipe the worker wants to cut
  const preferredId = Number(params.get('item')) || null;
  const preferredMaterial = params.get('material') || '';

  const [materials, , loadError] = useList('/materials/');
  // The lengths of each material cut most often, as buttons on the card
  const quickOf = useQuickLengths('cut');
  const [materialId, setMaterialId] = useState(preferredMaterial);
  const [draft, setDraft] = useState(() => stockDraft(preferredId));
  const [plan, setPlan] = useState(null);
  // Signature of the list the plan was made for; a plan for another list is stale
  const [planFor, setPlanFor] = useState('');
  const [planError, setPlanError] = useState('');
  // Bumped to ask for a new layout of the same list (after a failed cut)
  const [refresh, setRefresh] = useState(0);
  // Finished cut operations, shown until the next cut
  const [result, setResult] = useState(null);
  const { error, notice, busy, run } = useAction();
  // Jobs done lately in this browser, offered for a one-click repeat
  const [recent, setRecent] = useState(loadRecent);

  const material = materials.find((m) => String(m.id) === String(materialId));
  const signature = planSignature(draft);
  const hasLines = planRequest(draft).materials.length > 0;

  // Ask the server for the layout whenever the list changes; a short pause
  // lets the worker finish typing a number first
  useEffect(() => {
    if (!hasLines) return undefined;
    let current = true;
    const timer = setTimeout(() => {
      api('/assemblies/plan', { method: 'POST', body: JSON.parse(signature) })
        .then((found) => {
          if (!current) return;
          setPlan(found);
          setPlanFor(signature);
          setPlanError('');
        })
        .catch((err) => current && setPlanError(cutErrorText(err.message)));
    }, 350);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [signature, hasLines, refresh]);

  const fresh = hasLines && plan !== null && planFor === signature;
  const ready = fresh && plan.ok && allLinesValid(draft) && cutsCount(plan) > 0;
  const sum = material ? totals(draft).materials.get(material.id) : null;

  const changeMaterial = (value) => {
    if (draft.cuts.length > 0 && !window.confirm('Сменить материал? Введённые куски будут убраны.')) return;
    setMaterialId(value);
    setDraft(stockDraft());
  };

  // Fill the list with an earlier job; the layout is asked for by itself
  const repeat = (entry) => {
    setResult(null);
    setMaterialId(String(entry.material_id));
    setDraft(fromRecent(entry));
  };

  const cut = async () => {
    if (busy || !ready) return;
    let operations = null;
    const ok = await run(async () => {
      try {
        operations = await api('/cuts/batch', { method: 'POST', body: batchRequest(plan, draft) });
      } catch (err) {
        // Stock may have changed meanwhile: ask for a new layout
        setRefresh((r) => r + 1);
        throw new Error(cutErrorText(err.message));
      }
    }, '');
    if (!ok) return;
    const updated = addRecent(recent, makeEntry(materialId, toRecentPieces(draft)));
    setRecent(updated);
    saveRecent(updated);
    setResult(operations);
    setDraft(stockDraft());
  };

  // Undo the cuts just made, newest first. Each cut is cancelled on its own,
  // so after a failure the cuts not yet undone stay on screen.
  const cancelResult = async () => {
    const codes = result.map((operation) => operation.source_item.code).join(', ');
    if (!window.confirm(`Отменить резку? Заготовки ${codes} вернутся на склад, куски будут отменены.`)) return;
    let undone = 0;
    const ok = await run(async () => {
      for (const operation of [...result].reverse()) {
        await api(`/cuts/${operation.id}/cancel`, { method: 'POST' });
        undone += 1;
      }
    }, `Резка отменена: ${codes} снова на складе`);
    if (ok) setResult(null);
    else if (undone > 0) setResult(result.slice(0, result.length - undone));
  };

  // A job for a material that has been deleted since cannot be repeated
  const materialName = (id) => materials.find((m) => m.id === id)?.name;
  const shownRecent = recent.filter((entry) => materialName(entry.material_id));

  const actions = {
    add: (line) => {
      setResult(null);
      setDraft(addStockPieces(draft, line.material_id, line.length_mm, line.quantity));
    },
    update: (id, change) => setDraft(updateLine(draft, 'cuts', id, change)),
    remove: (id) => setDraft(removeLine(draft, 'cuts', id)),
    missing: (item) => setDraft(markMissing(draft, item)),
    replace: (itemId, replacementId) => setDraft(replaceItem(draft, itemId, replacementId)),
  };
  const planned = fresh && material ? withOptions(plan.materials.find((m) => m.material.id === material.id)) : null;
  const count = fresh ? cutsCount(plan) : 0;

  return (
    <Layout title="Резка на склад">
      <section className="card">
        <p className="muted card-hint">
          Нарезать куски впрок: все они пойдут на склад с новыми номерами. Резать для изделия — в{' '}
          <Link to="/assembly">«Сборке»</Link>.
        </p>
        {materials.length === 0 && !loadError ? (
          <p className="muted">
            Сначала добавьте материал в <Link to="/catalog">справочниках</Link> и примите заготовки в разделе{' '}
            <Link to="/receive">«Приход»</Link>.
          </p>
        ) : (
          <>
            {shownRecent.length > 0 && (
              <div className="recent">
                <span className="muted">Недавние резки:</span>
                {shownRecent.map((entry) => (
                  <button
                    key={`${entry.material_id}:${describePieces(entry.pieces)}`}
                    type="button"
                    className="btn btn-ghost"
                    title="Заполнить список и подобрать заготовки"
                    disabled={busy}
                    onClick={() => repeat(entry)}
                  >
                    {materialName(entry.material_id)}: {describePieces(entry.pieces)}
                  </button>
                ))}
              </div>
            )}
            <div className="form-row">
              <label className="wide">
                Материал
                <select value={materialId} onChange={(e) => changeMaterial(e.target.value)} required>
                  <option value="">— выберите —</option>
                  {materials.map((m) => <option key={m.id} value={m.id}>{materialTitle(m)}</option>)}
                </select>
              </label>
            </div>
          </>
        )}

        {material && (
          <MaterialCard
            forStock
            material={material}
            lines={draft.cuts}
            planned={planned}
            planState={{ fresh, error: planError }}
            chosen={draft.chosen}
            unplaced={(line) => (fresh ? unplacedOf(plan, line) : 0)}
            actions={actions}
            quick={quickOf(material.id)}
            nav={null}
          />
        )}

        <ChoiceNotes
          missing={draft.missing}
          canReset={hasChoice(draft) && draft.cuts.length > 0}
          when="После резки"
          onRestore={(id) => setDraft(restoreItem(draft, id))}
          onReset={() => setDraft(resetChoice(draft))}
        />

        {sum && (
          <div className="cut-summary">
            <div>
              Кусков: <b>{sum.pieces}</b>, всего <b>{mm(sum.length_mm)}</b>
            </div>
          </div>
        )}
        {fresh && !plan.ok && (
          <p className="field-error">Не все куски помещаются в заготовки на складе. Уберите или уменьшите отмеченные.</p>
        )}

        {draft.cuts.length > 0 && (
          <button className="btn form-submit" type="button" disabled={busy || !ready} onClick={cut}>
            {count > 0 ? `Разрезать ${count} шт.` : 'Разрезать'}
          </button>
        )}
        <Messages error={error || loadError} notice={notice} />
      </section>

      {result && (
        <section className="card">
          <h2>
            Готово: {result.length === 1 ? `${result[0].source_item.code} разрезана` : `разрезано ${result.length} шт.`}
          </h2>
          <p className="muted card-hint">Напишите новые номера на кусках.</p>
          <div className="result-actions">
            {shownRecent.length > 0 && (
              <button type="button" className="btn" disabled={busy} onClick={() => repeat(shownRecent[0])}>
                Ещё раз так же
              </button>
            )}
            <button type="button" className="btn btn-ghost btn-warn" disabled={busy} onClick={cancelResult}>
              Отменить резку
            </button>
          </div>
          <div className="table-wrap">
            <Table>
              <thead>
                <tr>
                  <th>Из заготовки</th>
                  <th>Номер</th>
                  <th className="num">Длина, мм</th>
                  <th>Статус</th>
                  <th>Примечание</th>
                </tr>
              </thead>
              <tbody>
                {result.flatMap((operation) =>
                  operation.results.map((item, index) => (
                    <tr key={item.id} className={index === 0 ? 'group-start' : ''}>
                      <td className="code muted">{index === 0 ? operation.source_item.code : ''}</td>
                      <td className="code">{item.code}</td>
                      <td className="num">{item.length_mm.toLocaleString('ru-RU')}</td>
                      <td><span className={`status status-${item.status}`}>{STATUS_LABELS[item.status]}</span></td>
                      <td className="muted">{item.note || ''}</td>
                    </tr>
                  )),
                )}
              </tbody>
            </Table>
          </div>
        </section>
      )}
    </Layout>
  );
};
