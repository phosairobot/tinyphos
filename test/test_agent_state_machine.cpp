#include "../src/agent/AgentStateMachine.h"
#include "../include/AgentVisualProfiles.h"
#include <cassert>
#include <cstring>
#include <iostream>

int main() {
  AgentStateMachine machine;
  assert(machine.getState()==AgentState::OFFLINE);
  const AgentState states[]={AgentState::OFFLINE,AgentState::IDLE,AgentState::THINKING,
    AgentState::WORKING,AgentState::WAITING_USER,AgentState::DONE,AgentState::SUCCESS,
    AgentState::ERROR,AgentState::NOTIFICATION};
  const char* names[]={"OFFLINE","IDLE","THINKING","WORKING","WAITING_USER","DONE","SUCCESS","ERROR","NOTIFICATION"};
  for (unsigned i=0;i<sizeof(states)/sizeof(states[0]);++i) {
    AgentState parsed=AgentState::OFFLINE;
    assert(AgentStateMachine::parseState(names[i],parsed));
    assert(parsed==states[i]);
    assert(std::strcmp(AgentStateMachine::stateToString(states[i]),names[i])==0);
    if (i==0) assert(!machine.setState(states[i]));
    else assert(machine.setState(states[i]));
    assert(machine.getState()==states[i]);
    assert(!machine.setState(states[i]));
  }
  AgentState untouched=AgentState::WORKING;
  assert(!AgentStateMachine::parseState("THINK",untouched));
  assert(untouched==AgentState::WORKING);
  assert(std::strcmp(AgentStateMachine::stateToString(static_cast<AgentState>(255)),"UNKNOWN")==0);

  assert(agentVisualProfile(AgentState::OFFLINE).orbitColor565()==0x73D0);
  assert(agentVisualProfile(AgentState::IDLE).orbitColor565()==0x367D);
  assert(agentVisualProfile(AgentState::THINKING).orbitColor565()==0xAC1E);
  assert(agentVisualProfile(AgentState::WORKING).orbitColor565()==0x445F);
  assert(agentVisualProfile(AgentState::WAITING_USER).orbitColor565()==0xF629);
  assert(agentVisualProfile(AgentState::DONE).orbitColor565()==0x46F0);
  assert(agentVisualProfile(AgentState::SUCCESS).orbitColor565()==0x46F0);
  assert(agentVisualProfile(AgentState::ERROR).orbitColor565()==0xF24A);
  assert(agentVisualProfile(AgentState::NOTIFICATION).orbitColor565()==0xF467);
  assert(shouldApplyAgentVisualProfile(false,false)); // First remote profile takes control.
  assert(!shouldApplyAgentVisualProfile(false,true)); // Same state does not invalidate/redraw.
  assert(shouldApplyAgentVisualProfile(true,true)); // A changed state updates its color.
  std::cout << "Agent state and visual profile tests passed\n";
}
