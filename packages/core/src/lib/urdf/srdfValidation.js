// An SRDF read and checked against the URDF it plans for, as the engine's validator does it
// (`cad.srdf._source.parse_srdf_text` and `cad.srdf._validation`): the same planning groups, end effectors, group
// states and disabled pairs, the same findings in the same order and words, and the links each group reaches,
// which the robot payload's `srdf` block names.

import { byCodePoint, duplicateValues, Findings } from './urdfValidation.js';
import { attr, findAll, parseXml, pyFloat, pyRepr, stripped } from './pyForms.js';

const VIRTUAL_JOINT_TYPES = ['fixed', 'floating', 'planar'];
const KNOWN_ROBOT_CHILDREN = new Set(['group', 'group_state', 'end_effector', 'virtual_joint', 'passive_joint', 'disable_collisions',
  'enable_collisions', 'disable_default_collisions', 'link_sphere_approximation', 'joint_property']);
const KNOWN_GROUP_CHILDREN = new Set(['joint', 'link', 'chain', 'group']);
const UNKNOWN_ELEMENT_HINT = 'Unknown elements are silently ignored by MoveIt; check for typos.';
const TREE_SHAPE_CODES = new Set(['not_a_tree', 'joint_graph_cycle', 'disconnected_links', 'wrong_joint_count']);

const plain = tag => !tag.includes('}') && !tag.includes(':');

function reportDuplicates(names, result, display, label) {
  const duplicates = duplicateValues(names);
  if (duplicates.length) result.add('error', 'duplicate_name', `${display} has duplicate ${label} name(s): ${pyRepr(duplicates)}`, { path: '/robot' });
}

function childNames(element, tag, result, groupPath, display) {
  const names = [];
  for (const child of findAll(element, tag)) {
    const name = stripped(attr(child, 'name'));
    if (name) names.push(name);
    else {
      const group = attr(element, 'name');
      result.add('error', 'missing_group_member_name',
        `${display} planning group ${group === undefined ? 'None' : pyRepr(group)} ${tag} member requires a non-empty name`,
        { path: `${groupPath}/${tag}`, hint: 'Copy the joint/link name from the paired URDF, or the subgroup name from this SRDF.' });
    }
  }
  return names;
}

function disabledCollisionSource(reason) {
  const normalized = stripped(reason).toLowerCase();
  if (normalized.includes('adjacent')) return 'adjacent';
  if (['never', 'always', 'sample', 'default'].some(token => normalized.includes(token))) return 'sampled';
  if (normalized.includes('setup') || normalized.includes('assistant')) return 'setup_assistant';
  if (normalized.includes('assum')) return 'assumed';
  return 'manual';
}

/**
 * `parse_srdf_text`: the SRDF `text` (named `display` in a finding) as `{ source, result }`, `source` null where
 * there is any error.
 */
export function parseSrdfText(text, { display, DOMParser }) {
  const result = new Findings();
  const root = parseXml(text, DOMParser);
  if (root instanceof Error) {
    result.add('error', 'invalid_xml', `${display} could not be parsed as SRDF XML: ${root.message}`, { path: '/' });
    return { source: null, result };
  }
  if (root.tag !== 'robot') {
    result.add('error', 'invalid_root', `${display} root element must be <robot>`, { path: '/' });
    return { source: null, result };
  }
  const robotName = stripped(attr(root, 'name'));
  if (!robotName) result.add('error', 'missing_robot_name', `${display} robot name is required`, { path: '/robot' });
  for (const child of root.children) {
    if (plain(child.tag) && !KNOWN_ROBOT_CHILDREN.has(child.tag)) {
      result.add('warning', 'unknown_element', `unknown element <${child.tag}> under /robot`, { path: `/robot/${child.tag}`, hint: UNKNOWN_ELEMENT_HINT });
    }
  }

  const planningGroups = [], groupNames = [];
  for (const group of findAll(root, 'group')) {
    const name = stripped(attr(group, 'name'));
    const groupPath = name ? `/robot/group[@name='${name}']` : '/robot/group';
    if (!name) {
      result.add('error', 'missing_group_name', `${display} group name is required`, { path: groupPath });
      continue;
    }
    groupNames.push(name);
    for (const child of group.children) {
      if (plain(child.tag) && !KNOWN_GROUP_CHILDREN.has(child.tag)) {
        result.add('warning', 'unknown_element', `unknown element <${child.tag}> under ${groupPath}`, { path: `${groupPath}/${child.tag}`, hint: UNKNOWN_ELEMENT_HINT });
      }
    }
    planningGroups.push({
      name,
      jointNames: childNames(group, 'joint', result, groupPath, display),
      linkNames: childNames(group, 'link', result, groupPath, display),
      chains: findAll(group, 'chain').map(chain => ({ baseLink: stripped(attr(chain, 'base_link')), tipLink: stripped(attr(chain, 'tip_link')) })),
      subgroups: childNames(group, 'group', result, groupPath, display),
    });
  }
  reportDuplicates(groupNames, result, display, 'group');

  const virtualJoints = [], virtualNames = [];
  for (const element of findAll(root, 'virtual_joint')) {
    const name = stripped(attr(element, 'name'));
    const path = name ? `/robot/virtual_joint[@name='${name}']` : '/robot/virtual_joint';
    if (!name) {
      result.add('error', 'missing_virtual_joint_name', `${display} virtual_joint name is required`, { path });
      continue;
    }
    virtualNames.push(name);
    const type = stripped(attr(element, 'type')).toLowerCase();
    if (!VIRTUAL_JOINT_TYPES.includes(type)) {
      result.add('error', 'invalid_virtual_joint_type', `${display} virtual_joint ${pyRepr(name)} type must be one of: ${VIRTUAL_JOINT_TYPES.join(', ')}`, { path });
    }
    const parentFrame = stripped(attr(element, 'parent_frame')), childLink = stripped(attr(element, 'child_link'));
    if (!parentFrame) result.add('error', 'missing_parent_frame', `${display} virtual_joint ${pyRepr(name)} requires parent_frame`, { path });
    if (!childLink) result.add('error', 'missing_child_link', `${display} virtual_joint ${pyRepr(name)} requires child_link`, { path });
    virtualJoints.push({ name, type, parentFrame, childLink });
  }
  reportDuplicates(virtualNames, result, display, 'virtual_joint');

  const passiveJoints = [];
  for (const element of findAll(root, 'passive_joint')) {
    const name = stripped(attr(element, 'name'));
    if (!name) {
      result.add('error', 'missing_passive_joint_name', `${display} passive_joint name is required`, { path: '/robot/passive_joint' });
      continue;
    }
    passiveJoints.push(name);
  }
  reportDuplicates(passiveJoints, result, display, 'passive_joint');

  const endEffectors = [], effectorNames = [];
  for (const element of findAll(root, 'end_effector')) {
    const name = stripped(attr(element, 'name'));
    if (!name) {
      result.add('error', 'missing_end_effector_name', `${display} end_effector name is required`, { path: '/robot/end_effector' });
      continue;
    }
    effectorNames.push(name);
    endEffectors.push({ name, parentLink: stripped(attr(element, 'parent_link')), group: stripped(attr(element, 'group')),
      parentGroup: stripped(attr(element, 'parent_group')) });
  }
  reportDuplicates(effectorNames, result, display, 'end_effector');

  const groupStates = [], stateKeys = [];
  for (const element of findAll(root, 'group_state')) {
    const name = stripped(attr(element, 'name')), group = stripped(attr(element, 'group'));
    const statePath = name ? `/robot/group_state[@name='${name}']` : '/robot/group_state';
    if (!name || !group) {
      result.add('error', 'missing_group_state_identity', `${display} group_state requires name and group`, { path: statePath });
      continue;
    }
    stateKeys.push(`${group}/${name}`);
    const values = new Map(), jointNames = [];
    for (const joint of findAll(element, 'joint')) {
      const jointName = stripped(attr(joint, 'name'));
      if (!jointName) {
        result.add('error', 'missing_group_state_joint_name', `${display} group_state joint name is required`, { path: statePath });
        continue;
      }
      jointNames.push(jointName);
      const value = pyFloat(attr(joint, 'value'));
      if (value === null) {
        result.add('error', 'invalid_group_state_value', `${display} group_state ${pyRepr(name)} joint ${pyRepr(jointName)} value must be numeric`, { path: statePath });
        continue;
      }
      if (!Number.isFinite(value)) {
        result.add('error', 'nonfinite_group_state_value', `${display} group_state ${pyRepr(name)} joint ${pyRepr(jointName)} value must be finite`, { path: statePath });
        continue;
      }
      values.set(jointName, value);
    }
    reportDuplicates(jointNames, result, display, `group_state ${pyRepr(name)} joint`);
    groupStates.push({ name, group, values });
  }
  reportDuplicates(stateKeys, result, display, 'group_state');

  const disabledPairs = [], pairKeys = [];
  for (const element of findAll(root, 'disable_collisions')) {
    const link1 = stripped(attr(element, 'link1')), link2 = stripped(attr(element, 'link2'));
    const path = '/robot/disable_collisions';
    if (!link1 || !link2) {
      result.add('error', 'missing_collision_pair_links', `${display} disable_collisions requires link1 and link2`, { path });
      continue;
    }
    if (link1 === link2) {
      result.add('error', 'self_collision_pair', `${display} disable_collisions cannot repeat the same link`, { path });
      continue;
    }
    const reason = stripped(attr(element, 'reason'));
    if (!reason) {
      result.add('error', 'missing_collision_pair_reason', `${display} disable_collisions for ${pyRepr(link1)}/${pyRepr(link2)} requires a reason`, { path });
      continue;
    }
    pairKeys.push([link1, link2].sort(byCodePoint).join('/'));
    disabledPairs.push({ link1, link2, reason, source: disabledCollisionSource(reason) });
  }
  reportDuplicates(pairKeys, result, display, 'disable_collisions');

  if (result.errors.length) return { source: null, result };
  return { source: { robotName, planningGroups, endEffectors, groupStates, disabledPairs, virtualJoints, passiveJoints }, result };
}

/** `read_urdf_robot`: the paired URDF as the SRDF's checks read it (its links and joints), from its validation
 * (`checked`: `validateUrdfText`'s answer), or null with the finding that says why in `result`. */
export function pairedUrdfRobot(checked, display, result) {
  const { source, result: urdf } = checked;
  if (urdf.errors.length) {
    if (urdf.errors.every(finding => TREE_SHAPE_CODES.has(finding.code))) {
      result.add('warning', 'paired_urdf_not_a_tree', `paired URDF ${display} is not a single-rooted tree; chain and adjacency checks were skipped`,
        { path: '/robot', hint: 'Validate the URDF first: `cad inspect <file>`.' });
      return null;
    }
    result.add('error', 'invalid_paired_urdf', `paired URDF ${display} is not valid: ${urdf.errors[0].message}`,
      { path: '/robot', hint: 'Validate the URDF for the full report: `cad inspect <file>`.' });
    return null;
  }
  return { name: source.robotName, links: new Set(source.links),
    joints: new Map(source.joints.map(joint => [joint.name, joint])) };
}

/** `_joint_path_for_chain`: the joints from `base` to `tip`, parent to child, or none. */
function chainJoints(robot, base, tip) {
  if (!base || !tip || base === tip) return [];
  const byParent = new Map();
  for (const [name, joint] of robot.joints) {
    if (joint.parent && joint.child) {
      if (!byParent.has(joint.parent)) byParent.set(joint.parent, []);
      byParent.get(joint.parent).push([name, joint]);
    }
  }
  const stack = [[base, []]], visited = new Set();
  while (stack.length) {
    const [link, path] = stack.pop();
    if (link === tip) return path;
    if (visited.has(link)) continue;
    visited.add(link);
    for (const [name, joint] of [...(byParent.get(link) || [])].reverse()) if (joint.child) stack.push([joint.child, [...path, name]]);
  }
  return [];
}

const planned = joint => joint && joint.type !== 'fixed' && !joint.mimic;

function appendUnique(target, values) {
  for (const value of values) if (!target.includes(value)) target.push(value);
}

function groupJointNames(group, robot, groups, visited = new Set()) {
  const names = [];
  for (const name of group.jointNames) if (planned(robot.joints.get(name))) appendUnique(names, [name]);
  for (const link of group.linkNames) {
    for (const [name, joint] of robot.joints) if (joint.child === link && planned(joint)) appendUnique(names, [name]);
  }
  for (const chain of group.chains) {
    appendUnique(names, chainJoints(robot, chain.baseLink, chain.tipLink).filter(name => planned(robot.joints.get(name))));
  }
  if (group.name) visited.add(group.name);
  for (const subgroup of group.subgroups) {
    const key = stripped(subgroup);
    if (!key || visited.has(key)) continue;
    const found = groups.get(key);
    if (found) appendUnique(names, groupJointNames(found, robot, groups, visited));
  }
  return names;
}

/** `_link_names_for_group`: every link a planning group reaches. */
export function groupLinkNames(group, robot, groups, visited = new Set()) {
  const links = new Set(group.linkNames);
  const addJoint = (name) => {
    const child = robot.joints.get(name)?.child;
    if (child) links.add(child);
  };
  for (const name of group.jointNames) addJoint(name);
  for (const chain of group.chains) {
    links.add(chain.tipLink);
    for (const name of chainJoints(robot, chain.baseLink, chain.tipLink)) addJoint(name);
  }
  if (group.name) visited.add(group.name);
  for (const subgroup of group.subgroups) {
    const key = stripped(subgroup);
    if (!key || visited.has(key)) continue;
    const found = groups.get(key);
    if (found) for (const link of groupLinkNames(found, robot, groups, visited)) links.add(link);
  }
  links.delete('');
  return links;
}

function checkNamesExist(names, allowed, result, label, path) {
  for (const name of names) if (!allowed.has(name)) result.add('error', 'missing_name_reference', `${label} references missing name ${pyRepr(name)}`, { path });
}

function checkSubgroupCycles(groups, result) {
  const visited = new Set();
  for (const start of groups.keys()) {
    const pending = [[start, []]];
    while (pending.length) {
      const [name, path] = pending.pop();
      if (path.includes(name)) {
        const cycle = [...path.slice(path.indexOf(name)), name];
        result.add('error', 'subgroup_cycle', `planning subgroups form a cycle: ${cycle.join(' -> ')}`, { path: `/robot/group[@name='${name}']` });
        continue;
      }
      if (visited.has(name)) continue;
      visited.add(name);
      const group = groups.get(name);
      if (!group) continue;
      for (const subgroup of [...group.subgroups].reverse()) pending.push([subgroup, [...path, name]]);
    }
  }
}

function adjacentToAny(robot, parentLink, links) {
  for (const joint of robot.joints.values()) {
    if ((joint.parent === parentLink && links.has(joint.child)) || (joint.child === parentLink && links.has(joint.parent))) return true;
  }
  return false;
}

/** `validate_srdf_against_urdf`: every name the SRDF gives the URDF has, and is of the right kind and value. */
export function validateSrdfAgainstUrdf(source, robot, result) {
  const { links, joints } = robot;
  const groupNames = new Set(source.planningGroups.map(group => group.name));
  const groups = new Map(source.planningGroups.map(group => [group.name, group]));
  if (!groupNames.size) result.add('error', 'no_planning_groups', 'SRDF must define at least one planning group', { path: '/robot' });
  for (const group of source.planningGroups) {
    const groupPath = `/robot/group[@name='${group.name}']`;
    if (!group.jointNames.length && !group.linkNames.length && !group.chains.length && !group.subgroups.length) {
      result.add('error', 'empty_group', `SRDF planning group ${pyRepr(group.name)} must define joints, links, chains, or subgroups`, { path: groupPath });
    }
    checkNamesExist(group.jointNames, new Set(joints.keys()), result, `planning group ${pyRepr(group.name)} joint`, groupPath);
    checkNamesExist(group.linkNames, links, result, `planning group ${pyRepr(group.name)} link`, groupPath);
    checkNamesExist(group.subgroups, groupNames, result, `planning group ${pyRepr(group.name)} subgroup`, groupPath);
    for (const chain of group.chains) {
      let ok = true;
      for (const [end, link] of [['base_link', chain.baseLink], ['tip_link', chain.tipLink]]) {
        if (!links.has(link)) {
          result.add('error', 'missing_chain_link', `planning group ${pyRepr(group.name)} chain references missing ${end} ${pyRepr(link)}`, { path: `${groupPath}/chain` });
          ok = false;
        }
      }
      if (ok && !chainJoints(robot, chain.baseLink, chain.tipLink).length) {
        result.add('error', 'chain_not_a_path', `planning group ${pyRepr(group.name)} chain ${pyRepr(chain.baseLink)} -> ${pyRepr(chain.tipLink)} `
          + 'is not a parent-to-child path in the URDF tree', { path: `${groupPath}/chain` });
      }
    }
  }
  checkSubgroupCycles(groups, result);
  for (const joint of source.virtualJoints) {
    if (joint.childLink && !links.has(joint.childLink)) {
      result.add('error', 'missing_virtual_joint_child', `virtual_joint ${pyRepr(joint.name)} references missing child_link ${pyRepr(joint.childLink)}`,
        { path: `/robot/virtual_joint[@name='${joint.name}']` });
    }
  }
  const passive = new Set(source.passiveJoints);
  for (const name of source.passiveJoints) {
    if (!joints.has(name)) result.add('error', 'missing_passive_joint', `passive_joint references missing URDF joint ${pyRepr(name)}`, { path: '/robot/passive_joint' });
  }
  for (const effector of source.endEffectors) {
    const path = `/robot/end_effector[@name='${effector.name}']`;
    if (!links.has(effector.parentLink)) {
      result.add('error', 'missing_end_effector_parent_link', `end_effector ${pyRepr(effector.name)} references missing parent_link ${pyRepr(effector.parentLink)}`, { path });
    }
    if (!groupNames.has(effector.group)) {
      result.add('error', 'missing_end_effector_group', `end_effector ${pyRepr(effector.name)} references missing group ${pyRepr(effector.group)}`, { path });
    }
    if (effector.parentGroup && !groupNames.has(effector.parentGroup)) {
      result.add('error', 'missing_end_effector_parent_group', `end_effector ${pyRepr(effector.name)} references missing parent_group ${pyRepr(effector.parentGroup)}`, { path });
    }
    if (!effector.group || !groups.has(effector.group)) continue;
    const own = groupLinkNames(groups.get(effector.group), robot, groups);
    if (effector.parentGroup && groups.has(effector.parentGroup)) {
      const parentLinks = groupLinkNames(groups.get(effector.parentGroup), robot, groups);
      const overlap = [...own].filter(link => parentLinks.has(link)).sort(byCodePoint);
      if (overlap.length) {
        result.add('error', 'end_effector_group_overlap', `end_effector ${pyRepr(effector.name)} group shares link(s) with parent_group: ${pyRepr(overlap)}`, { path });
      }
      if (effector.parentLink && !parentLinks.has(effector.parentLink)) {
        result.add('error', 'end_effector_parent_link_outside_parent_group',
          `end_effector ${pyRepr(effector.name)} parent_link ${pyRepr(effector.parentLink)} is not in parent_group ${pyRepr(effector.parentGroup)}`, { path });
      }
    }
    if (own.size && !own.has(effector.parentLink) && !adjacentToAny(robot, effector.parentLink, own)) {
      result.add('error', 'end_effector_parent_link_not_adjacent', `end_effector ${pyRepr(effector.name)} parent_link ${pyRepr(effector.parentLink)} is not adjacent to its group`, { path });
    }
  }
  for (const state of source.groupStates) {
    const path = `/robot/group_state[@name='${state.name}']`;
    if (!groupNames.has(state.group)) {
      result.add('error', 'missing_group_state_group', `group_state ${pyRepr(state.name)} references missing group ${pyRepr(state.group)}`, { path });
      continue;
    }
    const inGroup = new Set(groupJointNames(groups.get(state.group), robot, groups));
    for (const [name, value] of state.values) {
      const joint = joints.get(name);
      if (!joint) {
        result.add('error', 'missing_group_state_joint', `group_state ${pyRepr(state.name)} joint references missing name ${pyRepr(name)}`, { path });
        continue;
      }
      if (passive.has(name)) {
        result.add('error', 'group_state_sets_passive_joint', `group_state ${pyRepr(state.name)} cannot set passive joint ${pyRepr(name)}`, { path });
        continue;
      }
      if (joint.type === 'fixed') {
        result.add('error', 'group_state_sets_fixed_joint', `group_state ${pyRepr(state.name)} cannot set fixed joint ${pyRepr(name)}`, { path });
        continue;
      }
      if (joint.mimic) {
        result.add('error', 'group_state_sets_mimic_joint', `group_state ${pyRepr(state.name)} cannot set mimic joint ${pyRepr(name)}`, { path });
        continue;
      }
      if (!inGroup.has(name)) {
        result.add('error', 'group_state_joint_not_in_group', `group_state ${pyRepr(state.name)} joint ${pyRepr(name)} is not in group ${pyRepr(state.group)}`, { path });
        continue;
      }
      if (joint.type === 'continuous') continue;
      if (typeof joint.lower === 'number' && value < joint.lower) {
        result.add('error', 'group_state_below_limit', `group_state ${pyRepr(state.name)} joint ${pyRepr(name)} is below its URDF lower limit`, { path });
      }
      if (typeof joint.upper === 'number' && value > joint.upper) {
        result.add('error', 'group_state_above_limit', `group_state ${pyRepr(state.name)} joint ${pyRepr(name)} is above its URDF upper limit`, { path });
      }
    }
  }
  for (const pair of source.disabledPairs) checkNamesExist([pair.link1, pair.link2], links, result, 'disable_collisions link', '/robot/disable_collisions');
}
