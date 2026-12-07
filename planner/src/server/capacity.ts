/**
 * Capacity rules for vacation requests. Pure functions, no database, so they are easy to test.
 *
 * spare      = how many more people could be off in that week before the shop drops below
 *              minimum staffing, according to the staffing forecast (rounded down)
 * remaining  = spare minus people already approved for that shop and week
 */

export type Decision = {
  status: "approved" | "declined";
  remainingBefore: number;
  remainingAfter: number;
  message: string;
};

export function spareCapacity(forecast: number, required: number): number {
  return Math.floor(forecast - required);
}

export function decide(spare: number, alreadyApproved: number, people: number): Decision {
  if (!Number.isInteger(people) || people < 1) {
    throw new Error("people must be a whole number of at least 1");
  }
  const remainingBefore = spare - alreadyApproved;
  const remainingAfter = remainingBefore - people;
  if (remainingAfter >= 0) {
    return {
      status: "approved",
      remainingBefore,
      remainingAfter,
      message: `Approved: ${remainingAfter} more people could still be off that week.`,
    };
  }
  const shortBy = -remainingAfter;
  return {
    status: "declined",
    remainingBefore,
    remainingAfter,
    message:
      remainingBefore > 0
        ? `Declined: only ${remainingBefore} can be off that week; ${people} would leave the shop ${shortBy} below minimum staffing.`
        : `Declined: the shop is already at or below minimum staffing that week.`,
  };
}
