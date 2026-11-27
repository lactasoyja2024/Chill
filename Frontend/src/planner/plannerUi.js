import { create } from 'zustand'

/** Planner UI state that must not be saved with the trip draft (not persisted). */
export const usePlannerUi = create((set) => ({
  // set by "หาร้านแถวนี้" on a day's warning: AddPanel opens its food tab around that block
  foodRequest: null,
  askFood: (day, blockId) => set({ foodRequest: { day, blockId, at: Date.now() } }),
}))
