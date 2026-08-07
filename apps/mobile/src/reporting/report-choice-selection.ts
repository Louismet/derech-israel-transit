interface ReportChoiceShape {
  arrival: {
    id: string;
    journeyPointId: string;
  };
}

interface ResolveReportChoiceOptions {
  requestedJourneyPointId?: string;
  explicitArrivalId?: string;
  displayLimit?: number;
}

export function includeExactReportChoice<T extends ReportChoiceShape>(
  choices: T[],
  exactChoice?: T,
) {
  if (
    !exactChoice
    || choices.some(({ arrival }) => (
      arrival.journeyPointId === exactChoice.arrival.journeyPointId
    ))
  ) {
    return choices;
  }
  return [exactChoice, ...choices];
}

export function resolveReportChoice<T extends ReportChoiceShape>(
  choices: T[],
  {
    requestedJourneyPointId,
    explicitArrivalId,
    displayLimit = 3,
  }: ResolveReportChoiceOptions,
) {
  const requestedChoice = requestedJourneyPointId
    ? choices.find(({ arrival }) => arrival.journeyPointId === requestedJourneyPointId)
    : undefined;
  const explicitChoice = explicitArrivalId
    ? choices.find(({ arrival }) => arrival.id === explicitArrivalId)
    : undefined;
  const selected = explicitChoice
    ?? (requestedJourneyPointId ? requestedChoice : choices[0]);
  const pinnedChoice = requestedChoice ?? explicitChoice;
  const displayedChoices = pinnedChoice
    ? [
        pinnedChoice,
        ...choices.filter(({ arrival }) => arrival.id !== pinnedChoice.arrival.id),
      ].slice(0, displayLimit)
    : choices.slice(0, displayLimit);

  return {
    displayedChoices,
    explicitChoice,
    requestedChoice,
    selected,
  };
}
