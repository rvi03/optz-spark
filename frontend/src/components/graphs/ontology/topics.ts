import { CORE_TOPIC_GRAPHS } from './topics-core';
import { EXTENDED_TOPIC_GRAPHS } from './topics-extended';
import type { OntologyTopicGraph } from './types';

export const TOPIC_GRAPHS: readonly OntologyTopicGraph[] = [
  ...CORE_TOPIC_GRAPHS,
  ...EXTENDED_TOPIC_GRAPHS,
];
