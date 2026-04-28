"""Test rápido del sistema de tracking de rueda."""
import src.dealer_signature as ds

# Limpiar estado
ds.set_dealer('test_juan')

print("=== RONDA 1: gira DERECHA, cae 1 ===")
ds.registrar_pre_giro('2', 'der', 2, 'medio')
ds.registrar_resultado('1', ds.DEFAULT_BUFFER_PATH)
estado = ds.get_estado_rueda()
print(f"  Slot actual:      {estado['slot_actual']} [{estado['simbolo_actual']}]")
print(f"  Historial lados:  {estado['historial_lados']}")
print(f"  Próximo lado:     {estado['proximo_lado']}")

print()
print("=== PREDICCIÓN para RONDA 2 (el modelo sabe que toca IZQUIERDA) ===")
pred = ds.predict_next_landing(ds.DEFAULT_BUFFER_PATH)
print(f"  Slot inicio:      {pred['slot_inicio']} [{pred['simbolo_inicio']}]")
print(f"  Lado predicho:    {pred['proximo_lado']}")
print(f"  Distancia:        ~{pred['dist_media']} slots")
print(f"  Slot destino:     {pred['slot_destino']} [{pred['simbolo_destino']}]")
print(f"  Confianza:        {pred['confianza']*100:.0f}%")
print(f"  Top 5 símbolos:")
for sym, prob in pred['top5_simbolos']:
    print(f"    {sym:15}: {prob*100:.1f}%")

print()
print("=== RONDA 2: gira IZQUIERDA (como predijo), cae 5 ===")
ds.registrar_pre_giro('1', 'izq', 2, 'medio')
ds.registrar_resultado('5', ds.DEFAULT_BUFFER_PATH)
estado = ds.get_estado_rueda()
print(f"  Slot actual:      {estado['slot_actual']} [{estado['simbolo_actual']}]")
print(f"  Historial lados:  {estado['historial_lados']}")
print(f"  Próximo lado:     {estado['proximo_lado']}  ← debería ser DER")

print()
print("=== RONDA 3: sin pre-giro, cae coin_flip (solo actualiza posición) ===")
ds.actualizar_posicion_rueda('coin_flip')
estado = ds.get_estado_rueda()
print(f"  Slot actual:      {estado['slot_actual']} [{estado['simbolo_actual']}]")
print(f"  Próximo lado:     {estado['proximo_lado']}  ← alternancia mantenida del pre-giro anterior")

print()
print("=== PREDICCIÓN para RONDA 4 ===")
pred = ds.predict_next_landing(ds.DEFAULT_BUFFER_PATH)
print(f"  Slot inicio:      {pred['slot_inicio']} [{pred['simbolo_inicio']}]")
print(f"  Lado predicho:    {pred['proximo_lado']}")
print(f"  Slot destino:     {pred['slot_destino']} [{pred['simbolo_destino']}]")
print(f"  Top 3:")
for sym, prob in pred['top5_simbolos'][:3]:
    print(f"    {sym:15}: {prob*100:.1f}%")

print()
print("✅ Test completado.")
